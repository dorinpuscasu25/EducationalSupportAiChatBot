import { useEffect, useRef, useState } from "react";

/** Long enough for any question; keeps a recording well under 10 MB. */
export const MAX_RECORDING_SECONDS = 8 * 60;

// Chrome, Firefox and new Safari record WebM; older iPhones only MP4.
const FORMATS = [
  { mime: "audio/webm;codecs=opus", type: "audio/webm", ext: "webm" },
  { mime: "audio/mp4", type: "audio/mp4", ext: "m4a" },
];

const pickFormat = () =>
  typeof MediaRecorder === "undefined" || !navigator.mediaDevices?.getUserMedia
    ? undefined
    : FORMATS.find((f) => MediaRecorder.isTypeSupported(f.mime));

export const canRecord = () => !!pickFormat();

export type Recorder = {
  state: "idle" | "starting" | "recording";
  seconds: number;
  error?: string;
  start: () => void;
  /** Ends the recording and hands it to `onRecorded`. */
  finish: () => void;
  /** Ends the recording and throws it away. */
  cancel: () => void;
};

/** Records from the microphone, one recording at a time. */
export function useRecorder(onRecorded: (file: File) => void): Recorder {
  const [state, setState] = useState<Recorder["state"]>("idle");
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState<string>();
  const recorder = useRef<MediaRecorder | null>(null);
  const keep = useRef(false);
  const mounted = useRef(true);
  const callback = useRef(onRecorded);
  useEffect(() => {
    callback.current = onRecorded;
  });

  const stop = (keepIt: boolean) => {
    keep.current = keepIt;
    if (recorder.current?.state === "recording") recorder.current.stop();
  };

  // Leaving the page turns the microphone off.
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      stop(false);
    };
  }, []);

  useEffect(() => {
    if (state !== "recording") return;
    const started = Date.now();
    const timer = setInterval(() => {
      const elapsed = Math.floor((Date.now() - started) / 1000);
      setSeconds(elapsed);
      if (elapsed >= MAX_RECORDING_SECONDS) stop(true);
    }, 250);
    return () => clearInterval(timer);
  }, [state]);

  const start = async () => {
    const format = pickFormat();
    if (!format) {
      setError("Browserul tău nu permite înregistrarea. Scrie mesajul.");
      return;
    }
    if (state !== "idle") return;
    setError(undefined);
    setSeconds(0);
    setState("starting");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const release = () => stream.getTracks().forEach((track) => track.stop());
      if (!mounted.current) {
        release();
        return;
      }
      const chunks: Blob[] = [];
      const active = new MediaRecorder(stream, {
        mimeType: format.mime,
        audioBitsPerSecond: 48_000,
      });
      active.ondataavailable = (event) => {
        if (event.data.size) chunks.push(event.data);
      };
      active.onstop = () => {
        release();
        recorder.current = null;
        if (!mounted.current) return;
        setState("idle");
        if (!keep.current || !chunks.length) return;
        callback.current(
          new File(chunks, `mesaj-vocal.${format.ext}`, { type: format.type }),
        );
      };
      recorder.current = active;
      keep.current = false;
      active.start();
      setState("recording");
    } catch (reason) {
      if (!mounted.current) return;
      setState("idle");
      setError(
        reason instanceof DOMException && reason.name === "NotAllowedError"
          ? "Permite accesul la microfon din setările browserului, apoi încearcă din nou."
          : "Nu am găsit un microfon.",
      );
    }
  };

  return {
    state,
    seconds,
    error,
    start: () => void start(),
    finish: () => stop(true),
    cancel: () => stop(false),
  };
}
