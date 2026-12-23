import { Button } from "@components/core/Button";
import { useFieldContext } from "@context/form.context";
import { useRef, type InputEvent } from "react";
import { LuArrowUp, LuMic, LuPaperclip, LuX } from "react-icons/lu";
import { twMerge } from "tailwind-merge";
import { CHAT_ATTACHMENT_ACCEPT, MAX_ATTACHMENTS } from "@config/files";
import { RecordingBar } from "@components/display/Recorder";
import { useMedia } from "@hooks/core.hooks";
import { useRecorder } from "@hooks/recorder.hook";

import styles from "./style.module.css";

type Props = {
  ref: React.Ref<HTMLDivElement>;
  disabled?: boolean;
  files: File[];
  /** Files picked, pasted or dropped; the conversation validates them. */
  onAddFiles: (files: File[]) => void;
  /** Why some files were not added. */
  notice?: string;
  onRemoveFile: (index: number) => void;
  onSubmit: (value: string) => void;
  /** A finished recording: sent at once, with whatever is in the composer. */
  onVoice: (recording: File) => void;
};

export const ChatInput: React.FC<Props> = ({
  ref,
  disabled,
  files,
  onAddFiles,
  onRemoveFile,
  notice,
  onSubmit,
  onVoice,
}) => {
  const recorder = useRecorder(onVoice);
  const recording = recorder.state === "recording";
  const field = useFieldContext<string>();
  const { isMobile } = useMedia();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const addFiles = onAddFiles;

  const handleChange = (event: InputEvent<HTMLDivElement>) => {
    const el = event.currentTarget;
    const text = el.textContent ?? "";

    if (text.trim() === "") {
      el.innerHTML = "";
      field.handleChange("");
      return;
    }

    field.handleChange(event.currentTarget.innerText);
  };

  const canSend =
    !disabled &&
    recorder.state === "idle" &&
    (!!field.state.value.trim() || files.length > 0);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "Enter" || e.shiftKey) return;
    e.preventDefault();
    // One reply at a time: Enter is blocked like the button.
    if (canSend) onSubmit(field.state.value);
  };

  // Screenshots pasted with Ctrl/Cmd+V are attached; text is pasted plain.
  const handlePaste = (event: React.ClipboardEvent<HTMLDivElement>) => {
    const pasted = Array.from(event.clipboardData.files);
    if (pasted.length) {
      event.preventDefault();
      addFiles(pasted);
      return;
    }
    const text = event.clipboardData.getData("text/plain");
    if (!text) return;
    event.preventDefault();
    document.execCommand("insertText", false, text);
  };

  return (
    <div
      className={`${styles.composer} relative w-full flex-1 rounded-lg border`}
    >
      {files.length > 0 && (
        <div className="flex flex-wrap gap-2 px-4 pt-3">
          {files.map((file, index) => (
            <div
              key={`${file.name}-${index}`}
              className="bg-background border-divider flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs"
            >
              <LuPaperclip className="size-3.5 shrink-0" />
              <span className="max-w-40 truncate">{file.name}</span>
              <button
                type="button"
                aria-label={`Elimină ${file.name}`}
                onClick={() => onRemoveFile(index)}
                className="text-secondary hover:text-primary ml-0.5"
              >
                <LuX className="size-3.5 cursor-pointer" />
              </button>
            </div>
          ))}
        </div>
      )}
      <div className="relative flex-1">
        <div
          ref={ref}
          onKeyDown={handleKeyDown}
          onPaste={handlePaste}
          contentEditable
          role="textbox"
          aria-label="Întrebarea ta"
          aria-multiline="true"
          suppressContentEditableWarning
          data-placeholder="Scrie sau spune ce se întâmplă în salonul tău…"
          autoFocus={!isMobile}
          className={twMerge(
            "max-h-[30dvh] min-h-14 w-full gap-2 overflow-y-auto px-4 py-3.5 wrap-anywhere whitespace-pre-wrap outline-0 sm:max-h-80",
            styles.input,
          )}
          onInput={handleChange}
        />
      </div>
      {(notice || recorder.error) && (
        <p role="alert" className="text-highlight px-4 pb-1 text-xs">
          {notice || recorder.error}
        </p>
      )}
      <div className="flex items-center justify-between gap-2 px-2.5 pb-2.5">
        {recording && (
          <RecordingBar
            recorder={recorder}
            finishLabel="Trimite mesajul vocal"
          />
        )}
        <div
          className={twMerge(
            "flex min-w-0 items-center gap-2",
            recording && "hidden",
          )}
        >
          <Button
            size="icon"
            className="bg-background/60 p-2"
            type="button"
            aria-label="Atașează fișiere sau capturi de ecran"
            title="Atașează poze, PDF, Word, Excel, PowerPoint, text sau audio"
            disabled={disabled || files.length >= MAX_ATTACHMENTS}
            onClick={() => fileInputRef.current?.click()}
          >
            <LuPaperclip className="text-primary size-5" />
          </Button>
          <Button
            size="icon"
            className="bg-background/60 p-2"
            // Disabled while tapped: the tap effect would keep it dimmed.
            animate={false}
            aria-label="Înregistrează un mesaj vocal"
            title="Înregistrează un mesaj vocal"
            disabled={
              disabled ||
              recorder.state !== "idle" ||
              files.length >= MAX_ATTACHMENTS
            }
            onClick={recorder.start}
          >
            <LuMic className="text-primary size-5" />
          </Button>
          <span className="text-muted hidden truncate text-[11px] sm:inline">
            Enter trimite · Shift+Enter rând nou · lipește sau trage fișiere
            aici
          </span>
        </div>
        <input
          ref={fileInputRef}
          type="file"
          accept={CHAT_ATTACHMENT_ACCEPT}
          multiple
          className="hidden"
          onChange={(event) => {
            addFiles(Array.from(event.target.files ?? []));
            event.target.value = "";
          }}
        />
        <Button
          aria-label="Trimite"
          disabled={!canSend}
          size="icon"
          className={twMerge(
            "bg-primary hover:bg-soft p-2",
            recording && "hidden",
          )}
          onClick={() => onSubmit(field.state.value)}
        >
          <LuArrowUp className="text-background-dark size-5" />
        </Button>
      </div>
    </div>
  );
};
