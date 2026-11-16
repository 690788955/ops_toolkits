package runner

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"shell_ops/internal/config"
)

// 服务重启后，等待中的审批不能变成“谁也点不动”的死记录。
// 这组测试直接构造“重启前留在 result.json 里的状态”，再用 ResumeWorkflowApproval 接管，
// 断言：接管后 ApproveWorkflowNode 能成功投递，且下游节点真的被执行。

func newResumeTestWorkflow(flowURL, flow2URL string) *config.WorkflowConfig {
	return &config.WorkflowConfig{
		ID:     "demo.resume",
		Stages: []config.WorkflowStage{{ID: "change"}},
		Nodes: []config.WorkflowNode{
			{ID: "gate", Type: config.WorkflowNodeTypeApproval, StageID: "change", Order: 10,
				Approval: config.WorkflowApproval{Message: "改好配置后继续 {{ .env }}"}},
			{ID: "deploy", Type: config.WorkflowNodeTypeHTTP, StageID: "change", Order: 20,
				HTTP: config.WorkflowHTTP{URL: flowURL}},
			{ID: "verify", Type: config.WorkflowNodeTypeHTTP, StageID: "change", Order: 30,
				HTTP: config.WorkflowHTTP{URL: flow2URL}},
		},
		Edges: []config.WorkflowEdge{{From: "gate", To: "deploy"}, {From: "deploy", To: "verify"}},
	}
}

// seedRestartedRun 模拟“重启前停在审批节点”的运行记录：running + waiting 审批 + snapshot 完整。
func seedRestartedRun(t *testing.T, r *Runner, workflow *config.WorkflowConfig, params map[string]string) (*RunRecord, string) {
	t.Helper()
	runID := "run-resume-" + strings.ReplaceAll(time.Now().Format("150405.000000"), ".", "")
	runDir := filepath.Join(r.RunsDir, runID)
	if err := os.MkdirAll(filepath.Join(runDir, "gate"), 0o755); err != nil {
		t.Fatalf("mkdir run dir: %v", err)
	}
	pending := ApprovalRecord{NodeID: "gate", Message: "改好配置后继续 prod", Status: ApprovalStatusWaiting, Since: time.Now().Add(-2 * time.Hour)}
	record := &RunRecord{
		ID:        runID,
		Kind:      "workflow",
		Target:    workflow.ID,
		Status:    "running",
		StartedAt: time.Now().Add(-3 * time.Hour),
		Params:    params,
		// gate 之前没有其他节点，所以 steps 里只有停在 waiting 的审批步骤。
		Steps:     []StepRecord{{ID: "gate", Type: config.WorkflowNodeTypeApproval, Status: "waiting", StartedAt: time.Now().Add(-2 * time.Hour)}},
		Approvals: []ApprovalRecord{pending},
		Snapshot:  newRunSnapshot(workflow, params),
	}
	if err := r.saveRecord(runDir, record); err != nil {
		t.Fatalf("seed run record: %v", err)
	}
	return record, runDir
}

func TestResumeWorkflowApprovalApprovesAndRunsDownstream(t *testing.T) {
	r, _ := newHTTPTestRunner(t)
	var deployCalls, verifyCalls int32
	deploy := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		atomic.AddInt32(&deployCalls, 1)
		w.WriteHeader(http.StatusOK)
	}))
	defer deploy.Close()
	verify := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		atomic.AddInt32(&verifyCalls, 1)
		w.WriteHeader(http.StatusOK)
	}))
	defer verify.Close()

	wf := newResumeTestWorkflow(deploy.URL, verify.URL)
	record, runDir := seedRestartedRun(t, r, wf, map[string]string{"env": "prod"})

	done := make(chan struct{})
	go func() {
		defer close(done)
		if _, err := r.ResumeWorkflowApproval(context.Background(), record, runDir); err != nil {
			t.Errorf("ResumeWorkflowApproval error: %v", err)
		}
	}()

	// 接管后闸门必须重新可用：这正是重启前做不到的那一步。
	waitForGate(t, record.ID, "gate")
	if err := ApproveWorkflowNode(record.ID, "gate", "配置已改好", "alice"); err != nil {
		t.Fatalf("ApproveWorkflowNode after restart error: %v", err)
	}
	select {
	case <-done:
	case <-time.After(10 * time.Second):
		t.Fatal("resumed run did not finish in time")
	}

	if got := atomic.LoadInt32(&deployCalls); got != 1 {
		t.Fatalf("deploy node calls = %d, want 1", got)
	}
	if got := atomic.LoadInt32(&verifyCalls); got != 1 {
		t.Fatalf("verify node calls = %d, want 1", got)
	}
	saved, err := loadRecordFromDir(runDir)
	if err != nil {
		t.Fatalf("reload record: %v", err)
	}
	if saved.Status != "succeeded" {
		t.Fatalf("status = %q, want succeeded (error=%q)", saved.Status, saved.Error)
	}
	if len(saved.Approvals) != 1 || saved.Approvals[0].Status != ApprovalStatusApproved {
		t.Fatalf("approvals = %#v, want single approved", saved.Approvals)
	}
	if saved.Approvals[0].Reviewer != "alice" {
		t.Fatalf("reviewer = %q, want alice", saved.Approvals[0].Reviewer)
	}
	// 等待时长要跨重启延续，不能被重置成“刚刚开始等”。
	if waited := saved.Approvals[0].DecidedAt.Sub(saved.Approvals[0].Since); waited < time.Hour {
		t.Fatalf("waited = %v, want >= 1h (since preserved across restart)", waited)
	}
	gateStep := findStepForTest(t, saved, "gate")
	if gateStep.Status != "succeeded" {
		t.Fatalf("gate step status = %q, want succeeded", gateStep.Status)
	}
}

func TestResumeWorkflowApprovalRejectFailsRun(t *testing.T) {
	r, _ := newHTTPTestRunner(t)
	var calls, secondCalls int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		atomic.AddInt32(&calls, 1)
		w.WriteHeader(http.StatusOK)
	}))
	defer server.Close()

	// 两个不同 URL 分别计数：共用一个 server 时计数器无法区分是哪个节点被调用，
	// 会让“驳回后未执行下游”的断言失去意义。
	second := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		atomic.AddInt32(&secondCalls, 1)
		w.WriteHeader(http.StatusOK)
	}))
	defer second.Close()
	wf := newResumeTestWorkflow(server.URL, second.URL)
	record, runDir := seedRestartedRun(t, r, wf, map[string]string{"env": "prod"})

	done := make(chan struct{})
	go func() {
		defer close(done)
		_, _ = r.ResumeWorkflowApproval(context.Background(), record, runDir)
	}()
	waitForGate(t, record.ID, "gate")
	if err := RejectWorkflowNode(record.ID, "gate", "配置写错了", "bob"); err != nil {
		t.Fatalf("RejectWorkflowNode after restart error: %v", err)
	}
	select {
	case <-done:
	case <-time.After(10 * time.Second):
		t.Fatal("resumed run did not finish in time")
	}
	if got := atomic.LoadInt32(&calls) + atomic.LoadInt32(&secondCalls); got != 0 {
		t.Fatalf("downstream calls = %d, want 0 after reject", got)
	}
	saved, err := loadRecordFromDir(runDir)
	if err != nil {
		t.Fatalf("reload record: %v", err)
	}
	if saved.Status != "failed" {
		t.Fatalf("status = %q, want failed", saved.Status)
	}
	if !strings.Contains(saved.Error, "被驳回") {
		t.Fatalf("error = %q, want 被驳回", saved.Error)
	}
	if saved.Approvals[0].Status != ApprovalStatusRejected || saved.Approvals[0].Reviewer != "bob" {
		t.Fatalf("approvals = %#v, want rejected by bob", saved.Approvals)
	}
}

// 只有“快照完整、状态仍 running”的运行才允许接管；否则必须留给 reconcile 作废。
func TestResumableApprovalRunsFiltersUnrecoverableRecords(t *testing.T) {
	wf := &config.WorkflowConfig{
		ID:     "demo.filter",
		Stages: []config.WorkflowStage{{ID: "s"}},
		Nodes: []config.WorkflowNode{
			{ID: "gate", Type: config.WorkflowNodeTypeApproval, StageID: "s", Order: 10},
		},
	}
	base := func(mutate func(*RunRecord)) RunRecord {
		record := RunRecord{
			ID:        "run-filter",
			Kind:      "workflow",
			Status:    "running",
			Approvals: []ApprovalRecord{{NodeID: "gate", Status: ApprovalStatusWaiting, Since: time.Now()}},
			Snapshot:  newRunSnapshot(wf, nil),
		}
		if mutate != nil {
			mutate(&record)
		}
		return record
	}

	cases := []struct {
		name   string
		record RunRecord
		want   bool
	}{
		{"完整记录可接管", base(nil), true},
		{"已结束的不能接管", base(func(r *RunRecord) { r.Status = "succeeded" }), false},
		{"工具运行不能接管", base(func(r *RunRecord) { r.Kind = "tool" }), false},
		{"没有快照不能接管", base(func(r *RunRecord) { r.Snapshot = nil }), false},
		{"审批节点已删除不能接管", base(func(r *RunRecord) { r.Approvals[0].NodeID = "gone" }), false},
		{"已进入恢复流程不能接管", base(func(r *RunRecord) { r.Pending = &PendingState{Status: PendingStatusPending} }), false},
		{"没有 waiting 审批不能接管", base(func(r *RunRecord) { r.Approvals[0].Status = ApprovalStatusApproved }), false},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			got := ResumableApprovalRuns([]RunRecord{tc.record})
			if (len(got) == 1) != tc.want {
				t.Fatalf("resumable = %d records, want resumable=%v", len(got), tc.want)
			}
		})
	}
}

// 接管前闸门必须是空的、接管中必须可投递——这是重启前后唯一的行为差异点。
func TestResumeWorkflowApprovalReopensGate(t *testing.T) {
	r, _ := newHTTPTestRunner(t)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { w.WriteHeader(http.StatusOK) }))
	defer server.Close()
	wf := newResumeTestWorkflow(server.URL, server.URL)
	record, runDir := seedRestartedRun(t, r, wf, map[string]string{"env": "prod"})

	if _, ok := PendingApproval(record.ID); ok {
		t.Fatal("闸门在接管前不应存在")
	}
	done := make(chan struct{})
	go func() {
		defer close(done)
		_, _ = r.ResumeWorkflowApproval(context.Background(), record, runDir)
	}()
	waitForGate(t, record.ID, "gate")
	if err := ApproveWorkflowNode(record.ID, "gate", "", ""); err != nil {
		t.Fatalf("approve: %v", err)
	}
	<-done
	if _, ok := PendingApproval(record.ID); ok {
		t.Fatal("闸门在结束后应被释放")
	}
}

// 启动扫描必须把取消句柄交给调用方，并在运行真正结束后通知调用方清理；
// 只登记不清理会让已结束的运行永久占着活动表。
func TestRecoverOrphanApprovalRunsRegistersAndReleasesHandle(t *testing.T) {
	r, _ := newHTTPTestRunner(t)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { w.WriteHeader(http.StatusOK) }))
	defer server.Close()
	wf := newResumeTestWorkflow(server.URL, server.URL)
	record, _ := seedRestartedRun(t, r, wf, map[string]string{"env": "prod"})

	started := make(chan string, 1)
	finished := make(chan string, 1)
	result := r.RecoverOrphanApprovalRunsWith(context.Background(), []RunRecord{*record}, func(id string) (string, error) {
		return filepath.Join(r.RunsDir, id), nil
	}, func(id string, cancel context.CancelFunc) {
		started <- id
	}, func(id string) {
		finished <- id
	})
	if len(result.Resumed) != 1 || result.Resumed[0] != record.ID {
		t.Fatalf("resumed = %#v, want [%s]", result.Resumed, record.ID)
	}
	select {
	case id := <-started:
		if id != record.ID {
			t.Fatalf("onStart id = %q, want %q", id, record.ID)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("onStart 未被调用")
	}
	waitForGate(t, record.ID, "gate")
	if err := ApproveWorkflowNode(record.ID, "gate", "ok", "tester"); err != nil {
		t.Fatalf("approve: %v", err)
	}
	select {
	case id := <-finished:
		if id != record.ID {
			t.Fatalf("onDone id = %q, want %q", id, record.ID)
		}
	case <-time.After(10 * time.Second):
		t.Fatal("onDone 未被调用")
	}
	if _, ok := PendingApproval(record.ID); ok {
		t.Fatal("结束闸门后不应仍在等待")
	}
}

// 重启不能让节点的等待上限重新开始：已等待超过 timeout 的运行应当在接管时立即超时。
func TestResumeWorkflowApprovalKeepsOriginalTimeoutDeadline(t *testing.T) {
	r, _ := newHTTPTestRunner(t)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { w.WriteHeader(http.StatusOK) }))
	defer server.Close()
	wf := newResumeTestWorkflow(server.URL, server.URL)
	wf.Nodes[0].Approval.Timeout = "1h"
	record, runDir := seedRestartedRun(t, r, wf, map[string]string{"env": "prod"})
	// 重启前已经等了 2 小时，超过节点配置的 1 小时上限。
	record.Approvals[0].Since = time.Now().Add(-2 * time.Hour)
	if err := r.saveRecord(runDir, record); err != nil {
		t.Fatalf("rewrite record: %v", err)
	}

	status, err := r.ResumeWorkflowApproval(context.Background(), record, runDir)
	if err != nil {
		t.Fatalf("ResumeWorkflowApproval error: %v", err)
	}
	if status != "failed" {
		t.Fatalf("status = %q, want failed（已超过原始等待上限）", status)
	}
	saved, loadErr := loadRecordFromDir(runDir)
	if loadErr != nil {
		t.Fatalf("reload: %v", loadErr)
	}
	if saved.Approvals[0].Status != ApprovalStatusTimedOut {
		t.Fatalf("approval status = %q, want timed_out", saved.Approvals[0].Status)
	}
	if !strings.Contains(saved.Error, "等待超时") {
		t.Fatalf("error = %q, want 等待超时", saved.Error)
	}
}

func TestRemainingApprovalTimeoutContinuesFromOriginalSince(t *testing.T) {
	node := config.WorkflowNode{Approval: config.WorkflowApproval{Timeout: "1h"}}
	if got := remainingApprovalTimeout(node, nil, time.Now().Add(-30*time.Minute)); got <= 29*time.Minute || got > 31*time.Minute {
		t.Fatalf("remaining = %v, want ~30m", got)
	}
	if got := remainingApprovalTimeout(node, nil, time.Now().Add(-2*time.Hour)); got <= 0 || got > time.Second {
		t.Fatalf("expired remaining = %v, want immediate timeout", got)
	}
	if got := remainingApprovalTimeout(node, nil, time.Time{}); got != time.Hour {
		t.Fatalf("zero since = %v, want 1h", got)
	}
	if got := remainingApprovalTimeout(config.WorkflowNode{}, nil, time.Now()); got != 0 {
		t.Fatalf("no timeout = %v, want 0（一直等）", got)
	}
}

func findStepForTest(t *testing.T, record RunRecord, nodeID string) StepRecord {
	t.Helper()
	for _, step := range record.Steps {
		if step.ID == nodeID {
			return step
		}
	}
	t.Fatalf("step %s not found in %#v", nodeID, record.Steps)
	return StepRecord{}
}

// loadRecordFromDir 直接读 result.json，绕过 runner 自己的写路径，确保断言的是落盘内容。
func loadRecordFromDir(runDir string) (RunRecord, error) {
	var record RunRecord
	data, err := os.ReadFile(filepath.Join(runDir, "result.json"))
	if err != nil {
		return record, err
	}
	if err := json.Unmarshal(data, &record); err != nil {
		return record, err
	}
	return record, nil
}

// 启动流程会走两次接管（serve 的 PrepareRunsOnStartup + NewHandler 的后台扫描）。
// 第二次不能再接管一次，更不能因为“已有待确认的审批”把正在等人的运行判死。
func TestResumableApprovalRunsSkipsAlreadyGatedRun(t *testing.T) {
	r, _ := newHTTPTestRunner(t)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { w.WriteHeader(http.StatusOK) }))
	defer server.Close()
	wf := newResumeTestWorkflow(server.URL, server.URL)
	record, runDir := seedRestartedRun(t, r, wf, map[string]string{"env": "prod"})

	if got := len(ResumableApprovalRuns([]RunRecord{*record})); got != 1 {
		t.Fatalf("首次应可接管，got %d", got)
	}

	done := make(chan struct{})
	go func() {
		defer close(done)
		_, _ = r.ResumeWorkflowApproval(context.Background(), record, runDir)
	}()
	waitForGate(t, record.ID, "gate")

	// 闸门已在内存里，第二次扫描必须跳过它。
	if got := len(ResumableApprovalRuns([]RunRecord{*record})); got != 0 {
		t.Fatalf("已有闸门时不应再接管，got %d", got)
	}
	// 且运行不能被第二次扫描判死：它仍在等人工确认。
	saved, err := loadRecordFromDir(runDir)
	if err != nil {
		t.Fatalf("reload: %v", err)
	}
	if saved.Status != "running" {
		t.Fatalf("status = %q, want running（重复接管不应改状态）", saved.Status)
	}

	if err := ApproveWorkflowNode(record.ID, "gate", "ok", "tester"); err != nil {
		t.Fatalf("approve: %v", err)
	}
	<-done
}
