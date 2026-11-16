package server

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"shell_ops/internal/config"
	"shell_ops/internal/registry"
	"shell_ops/internal/runbundle"
	"shell_ops/internal/runner"
)

// 这一组测试针对「服务重启后审批还能不能点」这条客户可见的行为：
// 重启前停在审批节点的运行，重启后必须仍能通过 HTTP 接口确认，并真的继续跑下游。

// seedRestartedApprovalRun 直接落盘一条“重启前停在审批节点”的运行记录，
// 模拟进程已经被杀掉、内存闸门全部丢失的状态。
func seedRestartedApprovalRun(t *testing.T, reg *registry.Registry) string {
	t.Helper()
	runID := "run-restart-" + strings.ReplaceAll(time.Now().Format("150405.000000"), ".", "")
	// 用 runbundle 的目录解析，避免测试自己拼路径和实际约定不一致。
	runDir, err := runbundle.RunDir(reg, runID)
	if err != nil {
		t.Fatalf("run dir: %v", err)
	}
	if err := os.MkdirAll(filepath.Join(runDir, "gate"), 0o755); err != nil {
		t.Fatalf("mkdir: %v", err)
	}
	wf := &config.WorkflowConfig{
		ID:     "demo.restart",
		Stages: []config.WorkflowStage{{ID: "change"}},
		Nodes: []config.WorkflowNode{
			{ID: "gate", Type: config.WorkflowNodeTypeApproval, StageID: "change", Order: 10,
				Approval: config.WorkflowApproval{Message: "改好配置后继续"}},
			{ID: "after", Type: config.WorkflowNodeTypeApproval, StageID: "change", Order: 20,
				Approval: config.WorkflowApproval{Message: "第二道门"}},
		},
		Edges: []config.WorkflowEdge{{From: "gate", To: "after"}},
	}
	record := runner.RunRecord{
		ID:        runID,
		Kind:      "workflow",
		Target:    wf.ID,
		Status:    "running",
		StartedAt: time.Now().Add(-time.Hour),
		Params:    map[string]string{},
		Steps: []runner.StepRecord{{
			ID: "gate", Type: config.WorkflowNodeTypeApproval, Status: "waiting", StartedAt: time.Now().Add(-time.Hour),
		}},
		// 重启后的接管只信任运行快照：没有快照就没人能重建执行上下文。
		Snapshot: &runner.RunSnapshot{Workflow: wf, Params: map[string]string{}, CreatedAt: time.Now().Add(-time.Hour)},
		Approvals: []runner.ApprovalRecord{{
			NodeID: "gate", Message: "改好配置后继续", Status: runner.ApprovalStatusWaiting, Since: time.Now().Add(-time.Hour),
		}},
	}
	data, marshalErr := json.MarshalIndent(record, "", "  ")
	if marshalErr != nil {
		t.Fatalf("marshal: %v", marshalErr)
	}
	if writeErr := os.WriteFile(filepath.Join(runDir, "result.json"), data, 0o644); writeErr != nil {
		t.Fatalf("write result.json: %v", writeErr)
	}
	return runID
}

func TestRestartResumesWaitingApprovalThroughHTTP(t *testing.T) {
	reg := testRegistry(t)
	runID := seedRestartedApprovalRun(t, reg)

	// 启动前的状态：列表里能看到它在等审批，但内存里没有闸门。
	if _, ok := runner.PendingApproval(runID); ok {
		t.Fatal("重启前不应存在内存闸门")
	}
	// 启动接管与后续 HTTP 必须共用一个 handler/state，否则取消句柄登记在别处。
	handler, startupReport := NewHandlerWithStartupReport(reg)
	if resumed := startupReport(); len(resumed) != 1 || resumed[0] != runID {
		t.Fatalf("startupReport = %#v, want [%s]", resumed, runID)
	}
	if _, ok := runner.PendingApproval(runID); !ok {
		// 闸门由后台 goroutine 挂上，这里等到它真正可用为止。
		deadline := time.Now().Add(5 * time.Second)
		for !ok && time.Now().Before(deadline) {
			time.Sleep(10 * time.Millisecond)
			_, ok = runner.PendingApproval(runID)
		}
		if !ok {
			t.Fatal("接管后闸门应重新存在")
		}
	}

	// 重启后列表必须仍把它报成“待审批且可提交”，否则前端不会显示审批条。
	list := getJSONBody(t, handler, "/api/runs/?awaiting=1&limit=0")
	var parsed struct {
		Data struct {
			Total int                      `json:"total"`
			Runs  []map[string]interface{} `json:"runs"`
		} `json:"data"`
	}
	if err := json.Unmarshal([]byte(list), &parsed); err != nil {
		t.Fatalf("解析运行列表失败: %v; body=%s", err, list)
	}
	if parsed.Data.Total != 1 || len(parsed.Data.Runs) != 1 {
		t.Fatalf("重启后 awaiting 列表 = %#v, want 1 条（body=%s）", parsed.Data, list)
	}
	entry := parsed.Data.Runs[0]
	if entry["id"] != runID || entry["awaiting_approval"] != true {
		t.Fatalf("重启后列表项 = %#v, want %s awaiting_approval", entry, runID)
	}
	if entry["approval_actionable"] != true {
		t.Fatalf("重启后 approval_actionable = %#v, want true", entry["approval_actionable"])
	}

	// 关键断言：重启后点确认必须成功，而不是 409「不在本进程执行」。
	req := httptest.NewRequest(http.MethodPost, "/api/runs/"+runID+"/approvals/gate/approve", strings.NewReader(`{"reviewer":"tester"}`))
	res := httptest.NewRecorder()
	handler.ServeHTTP(res, req)
	if res.Code != http.StatusOK {
		t.Fatalf("approve after restart status = %d, body = %s", res.Code, res.Body.String())
	}
	// 下游是第二道审批门，说明上游放行后流程真的继续走了。
	waitForRunBody(t, handler, runID, `"node_id":"after"`)

	// 关闭第二道门，让运行收敛，便于断言最终态。
	req = httptest.NewRequest(http.MethodPost, "/api/runs/"+runID+"/approvals/after/approve", strings.NewReader(`{}`))
	res = httptest.NewRecorder()
	handler.ServeHTTP(res, req)
	if res.Code != http.StatusOK {
		t.Fatalf("second approve status = %d, body = %s", res.Code, res.Body.String())
	}
	final := waitForRunBody(t, handler, runID, `"status":"succeeded"`)
	if !strings.Contains(final, `"status":"approved"`) {
		t.Fatalf("final record should contain approved approvals: %s", final)
	}
}

// 没有快照的运行不能被接管，必须留给既有 reconcile 收敛为失败（保持原有语义）。
func TestRestartSkipsUnrecoverableApprovalRun(t *testing.T) {
	reg := testRegistry(t)
	runID := "run-nosnap-" + strings.ReplaceAll(time.Now().Format("150405.000000"), ".", "")
	runDir := filepath.Join(reg.BaseDir, "runs", "logs", runID)
	if err := os.MkdirAll(runDir, 0o755); err != nil {
		t.Fatalf("mkdir: %v", err)
	}
	record := runner.RunRecord{
		ID: runID, Kind: "workflow", Target: "demo.gone", Status: "running",
		StartedAt: time.Now().Add(-time.Hour),
		Approvals: []runner.ApprovalRecord{{NodeID: "gate", Status: runner.ApprovalStatusWaiting, Since: time.Now()}},
		// 故意不放 Snapshot：老版本或损坏的记录无法安全重建执行上下文。
	}
	data, _ := json.MarshalIndent(record, "", "  ")
	if err := os.WriteFile(filepath.Join(runDir, "result.json"), data, 0o644); err != nil {
		t.Fatalf("write: %v", err)
	}
	// 只做启动扫描、不建 handler：建 handler 会拉起后台收敛，和下面手动调用抢同一个 result.json。
	if resumed := resumeOrphanApprovals(newServerState(reg)); len(resumed.Resumed) != 0 {
		t.Fatalf("无快照的运行不应被接管，got %#v", resumed.Resumed)
	}
	// 既有 reconcile 仍应把它收敛为失败，并作废等待中的审批。
	state := newServerState(reg)
	state.reconcileOrphanRuns(reg)
	saved, err := runbundle.LoadRecord(reg, runID)
	if err != nil {
		t.Fatalf("load: %v", err)
	}
	if saved.Status != "failed" {
		t.Fatalf("status = %q, want failed", saved.Status)
	}
	if len(saved.Approvals) != 1 || saved.Approvals[0].Status != runner.ApprovalStatusCancelled {
		t.Fatalf("approvals = %#v, want cancelled", saved.Approvals)
	}
}

// 重启接管后必须仍能取消运行：只挂闸门不登记取消句柄，会让“取消”一律 409，
// 客户想停掉一条等错了的审批时反而没了办法。
func TestRestartResumedApprovalRunCanBeCancelled(t *testing.T) {
	reg := testRegistry(t)
	runID := seedRestartedApprovalRun(t, reg)

	state := newServerState(reg)
	if resumed := resumeOrphanApprovals(state); len(resumed.Resumed) != 1 || resumed.Resumed[0] != runID {
		t.Fatalf("resume = %#v, want [%s]", resumed.Resumed, runID)
	}
	// 登记过的运行必须被判定为“活动”，否则 cancel / 部分守卫都会走错分支。
	if !state.hasActiveRun(runID) {
		t.Fatal("接管后应登记取消句柄（hasActiveRun 应为 true）")
	}
	if !state.cancelRun(runID) {
		t.Fatal("cancelRun 应能找到句柄")
	}
	// 取消后闸门释放、状态收敛，而不是继续挂着等人确认。
	time.Sleep(150 * time.Millisecond) // 等接管 goroutine 处理完取消并落盘
	deadline := time.Now().Add(5 * time.Second)
	for time.Now().Before(deadline) {
		if _, waiting := runner.PendingApproval(runID); !waiting {
			break
		}
		time.Sleep(10 * time.Millisecond)
	}
	if _, waiting := runner.PendingApproval(runID); waiting {
		t.Fatal("取消后闸门应被释放")
	}
	// 恢复的 goroutine 结束时必须把活动句柄摘掉：否则已结束的运行会永久占用运行表，
	// 挡住后续重跑/恢复动作。
	activeDeadline := time.Now().Add(5 * time.Second)
	for state.hasActiveRun(runID) && time.Now().Before(activeDeadline) {
		time.Sleep(10 * time.Millisecond)
	}
	if state.hasActiveRun(runID) {
		t.Fatal("恢复的运行结束后应释放活动句柄")
	}
	saved, err := runbundle.LoadRecord(reg, runID)
	if err != nil {
		t.Fatalf("load: %v", err)
	}
	if saved.Status == "running" {
		t.Fatalf("取消后状态不应仍是 running: %#v", saved)
	}
}
