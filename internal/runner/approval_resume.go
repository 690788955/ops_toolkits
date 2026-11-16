package runner

import (
	"context"
	"errors"
	"fmt"
	"path/filepath"
	"strings"
	"time"

	"shell_ops/internal/config"
	"shell_ops/internal/registry"
)

// 审批闸门是进程内的等待表，服务重启后 `approval.json` 里仍是 waiting 的记录会变成“孤儿”：
// 前端继续显示「等待审批」，点下去却是 409，只能等 reconcile 把它收敛成失败，整条流水线白等。
// 这里把孤儿审批重新挂上闸门（resume），让「审批 → 覆盖节点已配置的执行目标」这条链路
// 在重启后仍然可用；只能在运行记录仍完整可恢复时才做，否则一律走作废路径。
// approvalGateOpenTimeout 只约束“把闸门挂回内存”这一步的耗时上限，
// 不约束等待人工确认的时间——审批等多久由节点自己的 approval.timeout 决定。
const approvalGateOpenTimeout = 15 * time.Second

// ApprovalResumeResult 汇总本次重启扫描的结果，供 serve 启动日志输出。
type ApprovalResumeResult struct {
	Resumed []string // 已重新挂起、可继续确认的运行 ID
	Skipped []string // 因记录不完整或不可恢复而未接管的运行 ID
}

// ResumableApprovalRuns 返回启动时可以从孤儿审批恢复的工作流运行记录。
// 判定很保守：只有状态仍为 running、审批 status 为 waiting、且运行快照里有对应审批节点时才接管；
// 其余（快照缺失、节点已删除、运行已收敛）留给既有 reconcile 作废逻辑，避免把坏记录重新跑起来。
func ResumableApprovalRuns(records []RunRecord) []RunRecord {
	out := make([]RunRecord, 0)
	for _, record := range records {
		if record.Kind != "workflow" || record.Status != "running" {
			continue
		}
		approval, ok := WaitingApproval(record)
		if !ok {
			continue
		}
		wf := snapshotWorkflow(&record)
		if wf == nil {
			continue
		}
		if _, ok := findWorkflowNode(wf, approval.NodeID); !ok {
			continue
		}
		// 已进入恢复流程的运行不能重跑主链路，否则会和恢复动作抢同一份备份。
		if record.Pending != nil {
			continue
		}
		// 已经挂上闸门的不要再接管一次：启动扫描与 NewHandler 都会走这里，
		// 重复接管会撞上“已有待确认的审批”，反而把客户正在等的运行判死。
		if _, waiting := PendingApproval(record.ID); waiting {
			continue
		}
		out = append(out, record)
	}
	return out
}

// ResumeWorkflowApproval 在服务启动时接管一条停在审批节点的运行：重新挂闸门，
// 等人工确认后从该审批节点继续执行下游节点。
//
// 运行目录里的 result.json 是唯一事实来源：审批结论、步骤状态、运行终态都写回它；
// 与既有 runner 一致，同一次运行同一时刻只有一个写者（这里由 serverState 的运行锁保证）。
func (r *Runner) ResumeWorkflowApproval(ctx context.Context, record *RunRecord, runDir string) (string, error) {
	return r.resumeWithGate(ctx, record, runDir, nil)
}

// resumeWithGate 是接管的核心实现。gate 由调用方预先挂好并负责关闭（启动路径如此），
// 也可以传 nil 由本函数自己开——公开入口 ResumeWorkflowApproval 就走这条路。
func (r *Runner) resumeWithGate(ctx context.Context, record *RunRecord, runDir string, preopened *approvalGate) (string, error) {
	if record == nil {
		return "", fmt.Errorf("运行记录不能为空")
	}
	if record.Kind != "workflow" {
		return record.Status, fmt.Errorf("运行记录 %s 不是工作流，无法恢复审批", record.ID)
	}
	approval, ok := WaitingApproval(*record)
	if !ok {
		return record.Status, fmt.Errorf("运行 %s 没有等待中的审批", record.ID)
	}
	wf := snapshotWorkflow(record)
	if wf == nil {
		return record.Status, fmt.Errorf("运行 %s 的快照缺失，无法恢复审批", record.ID)
	}
	node, ok := findWorkflowNode(wf, approval.NodeID)
	if !ok {
		return record.Status, fmt.Errorf("运行快照中找不到审批节点 %s", approval.NodeID)
	}
	// 注意：这里给“挂闸门”留的上限只包住注册动作，不能包住整个等待。
	// 审批可能要等几小时，若把 WithTimeout 套在 waitApprovalDecision 上，
	// 到点就会把客户正在等的运行判成“等待被中断”，等于换个姿势又炸一遍。
	cancelCtx, cancel := context.WithCancel(ctx)
	defer cancel()

	stepRunDir := filepath.Join(runDir, node.ID)
	timeout := resumeApprovalTimeout(node, snapshotParams(record))
	appendApprovalLog(stepRunDir, fmt.Sprintf("服务重启后重新接管审批（原等待起始 %s）", approval.Since.Format(time.RFC3339)))
	// 先把“仍在等待、已被接管”落一次盘：接管本身是可见状态变化，
	// 即使随后进程再次崩溃，重启后也能看出这条运行被谁接管过、停在哪。
	_ = r.saveRecord(runDir, record)

	item, waitErr := r.awaitApprovalDecision(cancelCtx, record, node, timeout, stepRunDir, preopened)
	if item.Status == "" {
		// 闸门没能挂上（例如内存里已有同名等待）：这里不落盘、不改状态。
		// 挂不上通常意味着另一个扫描已经接管了它，把整个运行判死会误伤一条本来能继续等人确认的记录。
		return record.Status, fmt.Errorf("审批节点 %s 未能恢复等待：%w", node.ID, waitErr)
	}

	if waitErr != nil {
		record.Status = "failed"
		record.EndedAt = time.Now()
		record.Error = approvalFailureText(node, item, waitErr, timeout)
		markApprovalStep(record, node.ID, "failed", record.Error)
		writeApprovalMeta(stepRunDir, item)
		_ = r.saveRecord(runDir, record)
		return record.Status, nil
	}

	// 审批通过：从审批节点之后接着跑，前面已完成的步骤保持原样。
	record.Status = "running"
	record.Error = ""
	record.EndedAt = time.Time{}
	markApprovalStep(record, node.ID, "succeeded", "")
	writeApprovalMeta(stepRunDir, item)
	finalParams := snapshotParams(record)
	ordered, err := registry.OrderWorkflow(wf)
	if err != nil {
		return failResumedRun(r, record, runDir, err)
	}
	workflowContext, active, nodeByID, legacyLoopTargets, edgesByFrom, err := prepareWorkflowExecutionState(wf, finalParams)
	if err != nil {
		return failResumedRun(r, record, runDir, err)
	}
	// 必须先把审批结论写进上下文，下游模板 {{ .steps.<id>.approval.* }} 才拿得到。
	addApprovalContext(workflowContext, node.ID, item)
	if err := r.rebuildWorkflowContextFromSteps(workflowContext, record.Steps, nodeByID, runDir, edgesByFrom, active); err != nil {
		return failResumedRun(r, record, runDir, err)
	}
	// 驳回/超时/中断都必须真正终止这条运行。历史上这里只改 Status 就返回，下游照样会被执行，
	// 所以任何非通过结论都在这里提前返回，绝不进入执行分支。
	if item.Status != ApprovalStatusApproved {
		record.Status = "failed"
		record.EndedAt = time.Now()
		record.Error = approvalFailureText(node, item, nil, timeout)
		markApprovalStep(record, node.ID, "failed", record.Error)
		_ = r.saveRecord(runDir, record)
		return record.Status, nil
	}

	// 上游已完成的节点不再重跑：只执行审批节点之后仍未记录的节点。
	//
	// 这里刻意用“有没有 step 记录”判断而不是 active 标志：active 是靠上游节点执行时
	// 逐条边点亮并落盘的，而重建后的 map 是刚从快照算出来的全新状态，上游永远不会再执行一次来点亮它。
	// 若按 active 过滤，审批放行后下游会被全部判为“条件分支未激活”而跳过——正是重启前最容易踩的坑。
	executed := map[string]bool{}
	for _, step := range record.Steps {
		executed[step.ID] = true
	}
	executeOnly := map[string]bool{}
	for _, candidate := range ordered {
		if candidate.ID == node.ID || executed[candidate.ID] {
			continue
		}
		executeOnly[candidate.ID] = true
	}
	uploads := reusableUploadsForNodes(runDir, wf.Nodes, executeOnly)
	runErr := r.executeWorkflowNodes(ctx, wf, ordered, finalParams, uploads, nil, nil, record, runDir,
		workflowContext, active, nodeByID, legacyLoopTargets, edgesByFrom, executeOnly)
	if err := r.finalizeWorkflowRun(ctx, record, runDir, runErr); err != nil {
		return record.Status, err
	}
	return record.Status, nil
}

func failResumedRun(r *Runner, record *RunRecord, runDir string, err error) (string, error) {
	record.Status = "failed"
	record.EndedAt = time.Now()
	record.Error = err.Error()
	_ = r.saveRecord(runDir, record)
	return record.Status, err
}

// awaitApprovalDecision 负责“重新挂闸门”和“等决定”两步，调用方只关心结论与错误。
// preopened 非空时直接用它（调用方负责关闭），否则自己开。
func (r *Runner) awaitApprovalDecision(ctx context.Context, record *RunRecord, node config.WorkflowNode, timeout time.Duration, stepRunDir string, preopened *approvalGate) (ApprovalRecord, error) {
	index := findApprovalIndex(record, node.ID)
	gate := preopened
	if gate == nil {
		var since time.Time
		if index >= 0 {
			since = record.Approvals[index].Since
		}
		var err error
		gate, err = openApprovalGate(ctx, record.ID, node.ID, remainingApprovalTimeout(node, snapshotParams(record), since))
		if err != nil {
			return ApprovalRecord{}, err
		}
		defer closeApprovalGate(record.ID, node.ID, gate)
	}
	appendApprovalLog(stepRunDir, fmt.Sprintf("审批节点 %s 已恢复等待人工确认", node.ID))
	decision, waitErr := waitApprovalDecision(gate)
	switch {
	case waitErr == nil && decision.Approved:
		return finishApprovalAt(record, index, ApprovalStatusApproved, decision.Note, decision.Reviewer), nil
	case waitErr == nil:
		return finishApprovalAt(record, index, ApprovalStatusRejected, decision.Note, decision.Reviewer), nil
	case errors.Is(waitErr, errApprovalTimeout):
		return finishApprovalAt(record, index, ApprovalStatusTimedOut, "", ""), waitErr
	default:
		return finishApprovalAt(record, index, ApprovalStatusCancelled, "", ""), waitErr
	}
}

// resumeApprovalTimeout 复刻 runApprovalNode 的超时解析：模板按参数渲染后必须是正时长，
// 其余情况按“不设等待上限”处理——重启接管不额外改变原节点语义。
func resumeApprovalTimeout(node config.WorkflowNode, params map[string]string) time.Duration {
	text := strings.TrimSpace(renderTemplate(node.Approval.Timeout, params))
	if text == "" {
		return 0
	}
	parsed, err := time.ParseDuration(text)
	if err != nil || parsed <= 0 {
		return 0
	}
	return parsed
}

// remainingApprovalTimeout 把节点超时换算成“从重启这一刻起还剩多久”。
// 重启不能让等待上限重新开始：已经等够 timeout 的运行应立即超时，
// 否则客户配置的 1 小时等待会在每次重启后无限续期。
func remainingApprovalTimeout(node config.WorkflowNode, params map[string]string, since time.Time) time.Duration {
	timeout := resumeApprovalTimeout(node, params)
	if timeout <= 0 || since.IsZero() {
		return timeout
	}
	remaining := timeout - time.Since(since)
	if remaining <= 0 {
		// 不能返回 0（0 表示“一直等”），用一个极短时长让 waitApprovalDecision 立即超时。
		return time.Nanosecond
	}
	return remaining
}

func findApprovalIndex(record *RunRecord, nodeID string) int {
	for index := len(record.Approvals) - 1; index >= 0; index-- {
		if record.Approvals[index].NodeID == nodeID && record.Approvals[index].Status == ApprovalStatusWaiting {
			return index
		}
	}
	return -1
}

// finishApprovalAt 与 workflowExec.finishApproval 语义一致：只改状态与决定信息，保留开始时间。
func finishApprovalAt(record *RunRecord, index int, status, note, reviewer string) ApprovalRecord {
	if index < 0 || index >= len(record.Approvals) {
		return ApprovalRecord{}
	}
	item := record.Approvals[index]
	item.Status = status
	item.DecidedAt = time.Now()
	item.Note = strings.TrimSpace(note)
	item.Reviewer = strings.TrimSpace(reviewer)
	record.Approvals[index] = item
	return item
}

func approvalFailureText(node config.WorkflowNode, item ApprovalRecord, waitErr error, timeout time.Duration) string {
	switch item.Status {
	case ApprovalStatusRejected:
		return fmt.Sprintf("审批节点 %s 被驳回%s", node.ID, approvalNoteSuffix(item.Note))
	case ApprovalStatusTimedOut:
		return fmt.Sprintf("审批节点 %s 等待超时（%s）：没有收到人工确认", node.ID, timeout)
	case ApprovalStatusCancelled:
		return fmt.Sprintf("审批节点 %s 等待被中断：运行已取消或进程退出", node.ID)
	}
	if waitErr != nil {
		return fmt.Sprintf("审批节点 %s 等待中断：%v", node.ID, waitErr)
	}
	return fmt.Sprintf("审批节点 %s 未通过人工确认", node.ID)
}

func markApprovalStep(record *RunRecord, nodeID, status, reason string) {
	for index := range record.Steps {
		if record.Steps[index].ID != nodeID {
			continue
		}
		record.Steps[index].Status = status
		record.Steps[index].EndedAt = time.Now()
		record.Steps[index].Error = reason
		return
	}
}

// RecoverOrphanApprovalRuns 是启动扫描的入口：把快照完整的孤儿审批运行重新挂起，
// 其余不满足条件的记录原样返回，交回既有 reconcile 收敛为失败，保持原有语义。
func (r *Runner) RecoverOrphanApprovalRuns(ctx context.Context, records []RunRecord, runDirFor func(string) (string, error)) ApprovalResumeResult {
	return r.RecoverOrphanApprovalRunsWith(ctx, records, runDirFor, nil, nil)
}

// RecoverOrphanApprovalRunsWith 在接管时把每条运行的取消句柄交给调用方登记，结束时再通知调用方清理。
// 不登记的话，“取消运行”这个动作在重启后就点不动了——服务内部只认登记过的句柄，
// 会直接回 409，客户想停掉等错判的审批时反而没了办法；不在结束时清理，
// 已结束的运行会永远占着活动表，挡住后续的重跑/恢复动作。
func (r *Runner) RecoverOrphanApprovalRunsWith(ctx context.Context, records []RunRecord, runDirFor func(string) (string, error), onStart func(runID string, cancel context.CancelFunc), onDone func(runID string)) ApprovalResumeResult {
	result := ApprovalResumeResult{}
	candidates := ResumableApprovalRuns(records)
	if len(candidates) == 0 {
		return result
	}
	// 恢复是后台行为，不能拖住 serve 启动；每条运行独立 goroutine，失败只影响自己。
	for _, record := range candidates {
		record := record
		if runDirFor == nil {
			result.Skipped = append(result.Skipped, record.ID)
			continue
		}
		runDir, err := runDirFor(record.ID)
		if err != nil {
			result.Skipped = append(result.Skipped, record.ID)
			continue
		}
		result.Resumed = append(result.Resumed, record.ID)
		// 先同步把闸门挂上，再交给 goroutine 去等：否则调用方（服务启动路径）拿到取消句柄后
		// 立刻 cancel，goroutine 还没开始运行就被取消，接管直接失败——这正是“重启后想取消却点不动”的成因。
		runCtx, cancel := context.WithCancel(ctx)
		// 预先挂闸门时必须带上节点自己配置的 timeout（扣除重启前已等待的时间）：
		// 传 0 等于“永不超时”，重启后设置了等待上限的审批会一直挂着，客户永远等不到超时失败。
		gateTimeout := resumeNodeTimeout(&record)
		gate, gateErr := openApprovalGate(runCtx, record.ID, record.Approvals[approvalIndexOf(record)].NodeID, gateTimeout)
		if gateErr != nil {
			// 挂不上闸门：说明别的扫描已经接管，或这条运行已不合法。跳过，不落盘、不改状态。
			cancel()
			result.Resumed = result.Resumed[:len(result.Resumed)-1]
			result.Skipped = append(result.Skipped, record.ID)
			continue
		}
		if onStart != nil {
			onStart(record.ID, cancel)
		}
		go func(runCtx context.Context, cancel context.CancelFunc, record RunRecord, runDir string, gate *approvalGate, nodeID string) {
			defer cancel()
			defer closeApprovalGate(record.ID, nodeID, gate)
			if onDone != nil {
				defer onDone(record.ID)
			}
			_, _ = r.resumeWithGate(runCtx, &record, runDir, gate)
		}(runCtx, cancel, record, runDir, gate, record.Approvals[approvalIndexOf(record)].NodeID)
	}
	return result
}

// approvalIndexOf 返回运行记录里仍在等待的审批下标；没有则返回 -1。
func approvalIndexOf(record RunRecord) int {
	for index := len(record.Approvals) - 1; index >= 0; index-- {
		if record.Approvals[index].Status == ApprovalStatusWaiting {
			return index
		}
	}
	if len(record.Approvals) == 0 {
		return 0
	}
	return len(record.Approvals) - 1
}

// resumeNodeTimeout 从运行快照里取等待中那个审批节点的“剩余等待时长”：
// 节点 timeout 扣除重启前已经等过的时间。取不到就返回 0（不设上限），
// 与原节点“留空=一直等”的语义一致。
func resumeNodeTimeout(record *RunRecord) time.Duration {
	if record == nil {
		return 0
	}
	approval, ok := WaitingApproval(*record)
	if !ok {
		return 0
	}
	wf := snapshotWorkflow(record)
	if wf == nil {
		return 0
	}
	node, ok := findWorkflowNode(wf, approval.NodeID)
	if !ok {
		return 0
	}
	return remainingApprovalTimeout(node, snapshotParams(record), approval.Since)
}
