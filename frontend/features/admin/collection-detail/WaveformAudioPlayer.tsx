"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Pause, Play } from "lucide-react";
import { formatTime } from "./helpers";

export function WaveformAudioPlayer({ src, onPreviewClick }: { src: string; onPreviewClick: () => void }) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [duration, setDuration] = useState(0);
  const [currentTime, setCurrentTime] = useState(0);
  const animationRef = useRef<number | null>(null);

  const peaks = useMemo(() => {
    return Array.from({ length: 40 }, (_, index) => 0.25 + ((index * 17) % 75) / 100);
  }, []);

  const togglePlay = () => {
    if (!audioRef.current) return;
    if (isPlaying) {
      audioRef.current.pause();
      setIsPlaying(false);
    } else {
      audioRef.current
        .play()
        .then(() => setIsPlaying(true))
        .catch(console.error);
    }
  };

  const onTimeUpdate = () => {
    if (!audioRef.current) return;
    setCurrentTime(audioRef.current.currentTime);
  };

  const onLoadedMetadata = () => {
    if (!audioRef.current) return;
    setDuration(audioRef.current.duration);
  };

  const onAudioEnded = () => {
    setIsPlaying(false);
    setCurrentTime(0);
  };

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const draw = () => {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      const progress = duration > 0 ? currentTime / duration : 0;
      const barWidth = canvas.width / peaks.length;

      peaks.forEach((peak, i) => {
        const x = i * barWidth;
        const isPlayed = i / peaks.length <= progress;

        let scale = 1;
        if (isPlaying && Math.abs(i / peaks.length - progress) < 0.1) {
          scale = 1 + Math.sin(Date.now() * 0.015) * 0.2;
        }

        const barHeight = canvas.height * peak * scale * 0.8;
        const y = (canvas.height - barHeight) / 2;

        ctx.fillStyle = isPlayed ? "rgba(16, 185, 129, 0.95)" : "rgba(148, 163, 184, 0.3)";
        ctx.beginPath();
        ctx.roundRect(x + 1, y, barWidth - 2, barHeight, 2);
        ctx.fill();
      });

      if (isPlaying) {
        animationRef.current = requestAnimationFrame(draw);
      } else {
        peaks.forEach((peak, i) => {
          const x = i * barWidth;
          const isPlayed = i / peaks.length <= progress;
          const barHeight = canvas.height * peak * 0.8;
          const y = (canvas.height - barHeight) / 2;
          ctx.fillStyle = isPlayed ? "rgba(16, 185, 129, 0.95)" : "rgba(148, 163, 184, 0.3)";
          ctx.beginPath();
          ctx.roundRect(x + 1, y, barWidth - 2, barHeight, 2);
          ctx.fill();
        });
      }
    };

    draw();

    return () => {
      if (animationRef.current) cancelAnimationFrame(animationRef.current);
    };
  }, [currentTime, duration, isPlaying, peaks]);

  return (
    <div className="bg-foreground/[0.03] border-foreground/5 flex max-w-[18rem] min-w-[15rem] items-center gap-3 rounded-2xl border p-3 dark:border-white/5 dark:bg-slate-950/40">
      <audio
        ref={audioRef}
        src={src}
        onTimeUpdate={onTimeUpdate}
        onLoadedMetadata={onLoadedMetadata}
        onEnded={onAudioEnded}
        className="hidden"
      />
      <div className="flex shrink-0 flex-col gap-2">
        <button
          type="button"
          onClick={togglePlay}
          className="flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-lg bg-emerald-500 text-slate-950 transition hover:bg-emerald-400 active:scale-95"
        >
          {isPlaying ? (
            <Pause size={12} className="fill-current text-slate-950" />
          ) : (
            <Play size={12} className="ml-0.5 fill-current text-slate-950" />
          )}
        </button>
        <button
          type="button"
          onClick={onPreviewClick}
          className="bg-foreground/5 border-foreground/10 text-foreground hover:bg-foreground/10 flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-lg border text-[9px] font-black transition active:scale-95"
        >
          Open
        </button>
      </div>
      <div className="min-w-0 flex-1">
        <canvas ref={canvasRef} width={160} height={36} className="block h-9 w-full" />
        <div className="mt-1 flex items-center justify-between px-1 text-[8px] font-bold tracking-wider text-slate-500 uppercase">
          <span>{formatTime(currentTime)}</span>
          <span>{formatTime(duration)}</span>
        </div>
      </div>
    </div>
  );
}
