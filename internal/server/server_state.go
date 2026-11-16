package server

// 本文件是 serverState 的生命周期与运行记录持久化。
import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"

	"shell_ops/internal/market"
	"shell_ops/internal/registry"
	"shell_ops/internal/remoteexec"
	"shell_ops/internal/runbundle"
	"shell_ops/internal/runner"
	"shell_ops/internal/sshmgr"
)

func newServerState(reg *registry.Registry) *serverState {
	client := market.NewClient()
	client.BaseDir = reg.BaseDir
	return &serverState{
		reg:    reg,
		market: client,
		ssh:    sshmgr.NewManager(reg.BaseDir),
		active: map[string]context.CancelFunc{},
	}
}

func (s *serverState) registry() *registry.Registry {
	s.mu.RLock()
	defer s.mu.RUnlock()
	return s.reg
}

func (s *serverState) newRunner(reg *registry.Registry) *runner.Runner {
	r := runner.New(reg)
	r.SetRemoteExecutor(remoteexec.New(s.ssh))
	return r
}

func (s *serverState) swap(reg *registry.Registry) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.reg = reg
}

func (s *serverState) registerRun(id string, cancel context.CancelFunc) {
	s.runMu.Lock()
	defer s.runMu.Unlock()
	s.active[id] = cancel
}

func (s *serverState) finishRun(id string) {
	s.runMu.Lock()
	defer s.runMu.Unlock()
	delete(s.active, id)
}

func (s *serverState) hasActiveRun(id string) bool {
	s.runMu.Lock()
	defer s.runMu.Unlock()
	return s.active[id] != nil
}

// claimRun 原子领取运行上的恢复动作；重复请求或运行中的任务会被拒绝。
func (s *serverState) claimRun(id string) (context.Context, context.CancelFunc, bool) {
	s.runMu.Lock()
	defer s.runMu.Unlock()
	if s.active[id] != nil {
		return nil, nil, false
	}
	ctx, cancel := context.WithCancel(context.Background())
	s.active[id] = cancel
	return ctx, cancel, true
}

func (s *serverState) cancelRun(id string) bool {
	s.runMu.Lock()
	cancel := s.active[id]
	s.runMu.Unlock()
	if cancel == nil {
		return false
	}
	cancel()
	return true
}

func (s *serverState) reconcileRunRecord(reg *registry.Registry, id string) (runner.RunRecord, error) {
	s.runFileMu.Lock()
	defer s.runFileMu.Unlock()
	record, err := runbundle.LoadRecord(reg, id)
	if err != nil {
		return runner.RunRecord{}, err
	}
	if s.hasActiveRun(record.ID) {
		return record, nil
	}
	// 服务重启后被接管的审批运行同样“活着”（闸门在内存里），不能按孤儿判死。
	if _, waiting := runner.PendingApproval(record.ID); waiting {
		return record, nil
	}
	interrupted := markInterruptedRecoveryAttempts(&record)
	if record.Status != "running" {
		if interrupted {
			if err := saveRunRecord(reg, &record); err != nil {
				return runner.RunRecord{}, err
			}
		}
		return record, nil
	}
	record.EndedAt = time.Now()
	record.Status = "failed"
	record.Error = "运行任务不在当前进程执行：可能已异常退出、服务已重启，或该运行由 CLI 等其它进程启动；当前进程没有它的运行句柄。"
	for index := range record.Steps {
		if record.Steps[index].Status != "running" && record.Steps[index].Status != "waiting" {
			continue
		}
		record.Steps[index].Status = "failed"
		record.Steps[index].EndedAt = record.EndedAt
		record.Steps[index].Error = "运行任务已异常退出或服务已重启。"
	}
	// 审批闸门只存在于进程内，重启后没有可确认的对象，按作废记录，避免前端继续显示“等待审批”。
	for index := range record.Approvals {
		if record.Approvals[index].Status != runner.ApprovalStatusWaiting {
			continue
		}
		record.Approvals[index].Status = runner.ApprovalStatusCancelled
		record.Approvals[index].DecidedAt = record.EndedAt
		record.Approvals[index].Note = "该运行不在当前进程（已异常退出、服务已重启，或由 CLI 等其它进程启动），等待中的审批已作废"
	}
	if err := saveRunRecord(reg, &record); err != nil {
		return runner.RunRecord{}, err
	}
	return record, nil
}

func markInterruptedRecoveryAttempts(record *runner.RunRecord) bool {
	changed := false
	for index := range record.Attempts {
		if record.Attempts[index].Status != "running" {
			continue
		}
		record.Attempts[index].Status = "failed"
		record.Attempts[index].EndedAt = time.Now()
		record.Attempts[index].Error = "恢复动作已异常退出或服务已重启，请检查本次日志后继续处理。"
		changed = true
	}
	return changed
}

// 仅在已领取运行后调用，此时遗留 running attempt 一定来自已中断的恢复动作。
func loadClaimedRunRecord(state *serverState, reg *registry.Registry, id string) (runner.RunRecord, error) {
	record, err := loadRunRecord(state, reg, id)
	if err != nil {
		return record, err
	}
	if markInterruptedRecoveryAttempts(&record) {
		if err := saveRunRecord(reg, &record); err != nil {
			return record, err
		}
	}
	return record, nil
}

func (s *serverState) reconcileOrphanRuns(reg *registry.Registry) {
	if s == nil || reg == nil {
		return
	}
	items, err := s.listRunSummaries(reg)
	if err != nil {
		return
	}
	for _, item := range items {
		if (item.Status != "running" && item.Status != runner.RunStatusPending) || s.hasActiveRun(item.ID) {
			continue
		}
		// 已被接管、正在等人工确认的运行不是孤儿：它的闸门在内存里，收掉就等于重新判死。
		if _, waiting := runner.PendingApproval(item.ID); waiting {
			continue
		}
		_, _ = s.reconcileRunRecord(reg, item.ID)
	}
}

// startRunReconciler 在启动接管完成后，把剩下的孤儿运行收敛为失败。
// 接管由 NewHandler / NewHandlerWithStartupReport 在构造时同步完成，这里只做收敛：
// 顺序不能反，否则“停在审批节点、服务重启过”的运行会被当异常退出直接判死，
// 客户那条等了两小时的生产变更就白等了。
func (s *serverState) startRunReconciler() {
	go func() {
		s.reconcileOrphanRuns(s.registry())
	}()
}

// resumeOrphanApprovals 读取全部运行记录，把快照完整、只差人工确认的运行重新挂上闸门。
// 返回的恢复结果写入启动输出，方便现场确认“服务重启后有哪些运行还在等审批”。
func resumeOrphanApprovals(state *serverState) runner.ApprovalResumeResult {
	if state == nil || state.registry() == nil {
		return runner.ApprovalResumeResult{}
	}
	reg := state.registry()
	items, err := runbundle.List(reg)
	if err != nil {
		return runner.ApprovalResumeResult{}
	}
	records := make([]runner.RunRecord, 0, len(items))
	for _, item := range items {
		if !item.AwaitingApproval {
			continue
		}
		record, err := runbundle.LoadRecord(reg, item.ID)
		if err != nil {
			continue
		}
		records = append(records, record)
	}
	if len(records) == 0 {
		return runner.ApprovalResumeResult{}
	}
	// 必须用 state.newRunner：接管后会继续执行下游节点，SSH 等远程执行器要和服务内运行一致，
	// 裸 runner.New 拿到的是没有远程执行器的实例，重启后下游一旦有远程节点就会失败。
	// 取消句柄要登记进运行表，否则重启后“取消运行”会因为找不到句柄而一律 409；
	// 运行结束时再移除，避免已结束的运行永远占着活动表、挡住后续重跑。
	return state.newRunner(reg).RecoverOrphanApprovalRunsWith(context.Background(), records, func(id string) (string, error) {
		return runbundle.RunDir(reg, id)
	}, func(runID string, cancel context.CancelFunc) {
		state.registerRun(runID, cancel)
	}, func(runID string) {
		state.finishRun(runID)
	})
}

func saveRunRecord(reg *registry.Registry, record *runner.RunRecord) error {
	if record == nil || strings.TrimSpace(record.ID) == "" {
		return fmt.Errorf("运行记录 ID 不能为空")
	}
	runDir, err := runbundle.RunDir(reg, record.ID)
	if err != nil {
		return err
	}
	data, err := json.MarshalIndent(record, "", "  ")
	if err != nil {
		return err
	}
	tempPath := filepath.Join(runDir, fmt.Sprintf("result.json.%d.tmp", time.Now().UnixNano()))
	resultPath := filepath.Join(runDir, "result.json")
	if err := os.WriteFile(tempPath, data, 0o644); err != nil {
		return err
	}
	var lastErr error
	for attempt := 0; attempt < 25; attempt++ {
		if err := os.Rename(tempPath, resultPath); err == nil {
			return nil
		} else {
			lastErr = err
		}
		if err := os.Remove(resultPath); err != nil && !os.IsNotExist(err) {
			lastErr = err
			time.Sleep(20 * time.Millisecond)
			continue
		}
		if err := os.Rename(tempPath, resultPath); err == nil {
			return nil
		} else {
			lastErr = err
		}
		time.Sleep(20 * time.Millisecond)
	}
	_ = os.Remove(tempPath)
	return lastErr
}
