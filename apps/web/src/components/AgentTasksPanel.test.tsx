// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AgentTasksPanel } from "./AgentTasksPanel";
import { api } from "../lib/api";

vi.mock("../lib/api", () => ({ api: vi.fn() }));
const mockedApi = vi.mocked(api);
afterEach(cleanup);
beforeEach(() => mockedApi.mockReset());

const preview = { id: "preview-1", status: "pending", expires_at: "2030-01-01T00:00:00Z", arguments: { job_id: "job-1", content: "希望了解后端岗位，个人经历待补充。", reason: "整理本地草稿" }, result: {} };
const task = { id: "task-1", goal: "准备投递草稿", status: "waiting_user", result: { pending: [{ id: "interrupt-1", kind: "confirmation", preview }], budget: { tool_calls: 4, tool_limit: 12, model_calls: 5, model_limit: 24, active_seconds: 1.5 } }, previews: [preview] };

describe("AgentTasksPanel", () => {
  it("requires an explicit click and binds confirmation to the saved preview", async () => {
    mockedApi.mockResolvedValueOnce([task]).mockResolvedValueOnce(task).mockResolvedValueOnce({ ...task, status: "complete", result: {} });
    render(<AgentTasksPanel userId="user-1" />);
    fireEvent.click(screen.getByText(/协作任务/, { selector: "summary" }));
    await screen.findByText("准备投递草稿");
    fireEvent.click(screen.getByText("准备投递草稿"));
    await screen.findByText(preview.arguments.content);
    expect(mockedApi.mock.calls.every(([, init]) => !init?.method)).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "确认保存" }));
    await waitFor(() => expect(mockedApi).toHaveBeenCalledTimes(3));
    const [path, init] = mockedApi.mock.calls[2];
    expect(path).toBe("/api/v1/agent-tasks/task-1/resume");
    expect(JSON.parse(String(init?.body))).toMatchObject({ user_id: "user-1", interrupt_id: "interrupt-1", preview_id: "preview-1", approved: true });
  });

  it("reuses the request ID when a start request is retried after a network failure", async () => {
    mockedApi.mockResolvedValueOnce([]).mockRejectedValueOnce(new Error("连接中断")).mockResolvedValueOnce(task);
    render(<AgentTasksPanel userId="user-1" />);
    fireEvent.click(screen.getByText(/协作任务/, { selector: "summary" }));
    await screen.findByText(/还没有任务/);
    fireEvent.change(screen.getByLabelText("本次目标"), { target: { value: "准备投递草稿" } });
    fireEvent.click(screen.getByRole("button", { name: "开始协作任务" }));
    await screen.findByRole("alert");
    fireEvent.click(screen.getByRole("button", { name: "开始协作任务" }));
    await waitFor(() => expect(mockedApi).toHaveBeenCalledTimes(3));
    expect(JSON.parse(String(mockedApi.mock.calls[1][1]?.body)).request_id).toBe(JSON.parse(String(mockedApi.mock.calls[2][1]?.body)).request_id);
  });
});
