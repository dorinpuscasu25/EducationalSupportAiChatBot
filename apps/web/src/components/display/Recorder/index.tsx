import type { FC } from "react";
import { LuCheck, LuTrash2 } from "react-icons/lu";
import { Button } from "@components/core/Button";
import type { Recorder } from "@hooks/recorder.hook";

const clock = (seconds: number) =>
  `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

/** Shown while the microphone is on: how long, throw away, or done. */
export const RecordingBar: FC<{
  recorder: Recorder;
  /** What finishing does, e.g. "Trimite mesajul vocal". */
  finishLabel: string;
}> = ({ recorder, finishLabel }) => (
  <div className="flex w-full items-center justify-between gap-3">
    <Button
      size="icon"
      className="p-2"
      aria-label="Renunță la înregistrare"
      onClick={recorder.cancel}
    >
      <LuTrash2 className="size-5" />
    </Button>
    <p role="status" className="text-soft flex items-center gap-2 text-sm">
      <span className="bg-highlight size-2.5 animate-pulse rounded-full" />
      Te ascult…
      <span className="tabular-nums">{clock(recorder.seconds)}</span>
    </p>
    <Button
      size="icon"
      className="bg-primary hover:bg-soft p-2"
      aria-label={finishLabel}
      title={finishLabel}
      onClick={recorder.finish}
    >
      <LuCheck className="text-background-dark size-5" />
    </Button>
  </div>
);
