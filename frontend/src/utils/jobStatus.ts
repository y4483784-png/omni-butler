const STATUS_LABELS: Record<string, string> = {
  running: "进行中",
  waiting_person: "等待确认",
  waiting_resource: "等待中",
  completed: "已完成",
  stopped: "已停止",
};

const GOAL_LABELS: Record<string, string> = {
  "desktop io": "本机操作",
};

export function jobStatusLabel(status: string): string {
  return STATUS_LABELS[status] || status;
}

export function jobGoalLabel(goal: string): string {
  return GOAL_LABELS[goal] || goal;
}
