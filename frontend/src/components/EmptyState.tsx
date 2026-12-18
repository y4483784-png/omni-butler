import { useStore } from "../store/useStore";
import { BrandMark } from "./BrandMark";

type Props = {
  hint?: boolean;
  disabled?: boolean;
  onPick: (text: string) => void;
};

export function EmptyState({ hint = false, disabled = false, onPick }: Props) {
  const kbEnabled = useStore((s) => s.kbEnabled);
  const prompts = [
    "今天有什么安排",
    "帮我起草一封邮件",
    kbEnabled ? "根据已上传的文档回答一个问题" : "记住一个我的偏好",
  ];

  return (
    <div className="empty-state">
      <BrandMark />
      <p className="empty-state-greeting">今天想先做哪一件？</p>
      <div className="empty-state-prompts">
        {prompts.map((text) => (
          <button
            key={text}
            type="button"
            className="btn-secondary empty-state-prompt"
            disabled={disabled}
            onClick={() => onPick(text)}
          >
            {text}
          </button>
        ))}
      </div>
      {hint ? <p className="empty-state-hint">也可以从左侧打开已有会话</p> : null}
    </div>
  );
}
