"use client";

import Image from "next/image";
import { useEffect, useSyncExternalStore } from "react";
import { useRef } from "react";

const REDUCED_MOTION_QUERY = "(prefers-reduced-motion: reduce)";
const RESUME_KEY = "averqel-auth-video-t";
const CROSSFADE_MARGIN_SECONDS = 1.2;

const subscribeToReducedMotion = (callback: () => void) => {
  const query = window.matchMedia(REDUCED_MOTION_QUERY);
  query.addEventListener("change", callback);
  return () => query.removeEventListener("change", callback);
};

const getReducedMotionSnapshot = () =>
  typeof window !== "undefined" && typeof window.matchMedia === "function"
    ? window.matchMedia(REDUCED_MOTION_QUERY).matches
    : false;

const getServerReducedMotionSnapshot = () => false;

/**
 * Animated aurora background for the auth pages.
 * Footage: "Green Aurora Over Night Mountains Seamless Loop" by
 * RainMeditateHub (Pixabay 292822) — Pixabay Content License (free to use,
 * including commercially), used as the author's designed seamless loop
 * with its own frame as poster. Reduced-motion users get the static
 * poster only.
 *
 * The clip's start/end frames differ (the ISS camera keeps moving), so a
 * plain HTML loop visibly jumps. Two stacked <video> elements crossfade
 * into each other near the end for a seamless loop, and the playback
 * position is resumed from sessionStorage after reloads/navigation.
 */
export default function AuthVideoBackground() {
  const reducedMotion = useSyncExternalStore(
    subscribeToReducedMotion,
    getReducedMotionSnapshot,
    getServerReducedMotionSnapshot,
  );
  const firstVideoRef = useRef<HTMLVideoElement | null>(null);
  const secondVideoRef = useRef<HTMLVideoElement | null>(null);

  useEffect(() => {
    if (reducedMotion) return;
    const videos = [firstVideoRef.current, secondVideoRef.current].filter(
      (video): video is HTMLVideoElement => video !== null,
    );
    if (videos.length === 0) return;

    let activeIndex = 0;
    let swapping = false;
    let swapTimer: number | undefined;
    let resumeApplied = false;

    const savePosition = () => {
      const active = videos[activeIndex];
      if (!active || !Number.isFinite(active.currentTime)) return;
      try {
        window.sessionStorage.setItem(RESUME_KEY, String(active.currentTime));
      } catch {
        // Storage may be unavailable (private mode); position resume is best-effort.
      }
    };

    const applyResumePosition = () => {
      if (resumeApplied) return;
      resumeApplied = true;
      try {
        const saved = Number.parseFloat(window.sessionStorage.getItem(RESUME_KEY) || "");
        const [first] = videos;
        if (
          Number.isFinite(saved) &&
          saved > 0 &&
          Number.isFinite(first.duration) &&
          saved < first.duration - CROSSFADE_MARGIN_SECONDS - 0.5
        ) {
          first.currentTime = saved;
        }
      } catch {
        // Ignore unavailable storage.
      }
    };

    const swapToNextVideo = () => {
      if (swapping || videos.length < 2) return;
      swapping = true;
      const current = videos[activeIndex];
      const next = videos[1 - activeIndex];
      next.currentTime = 0;
      void next.play().catch(() => undefined);
      next.style.opacity = "1";
      current.style.opacity = "0";
      activeIndex = 1 - activeIndex;
      swapTimer = window.setTimeout(() => {
        current.pause();
        current.currentTime = 0;
        swapping = false;
      }, 1100);
    };

    const handlers = videos.map((video, index) => {
      const onTimeUpdate = () => {
        if (activeIndex !== index || swapping) return;
        if (video.duration > 4 && video.duration - video.currentTime < CROSSFADE_MARGIN_SECONDS) {
          swapToNextVideo();
        }
      };
      const onEnded = () => {
        if (activeIndex === index) swapToNextVideo();
      };
      video.addEventListener("timeupdate", onTimeUpdate);
      video.addEventListener("ended", onEnded);
      return { video, onTimeUpdate, onEnded };
    });

    const [first] = videos;
    if (first.readyState >= 1) {
      applyResumePosition();
    } else {
      first.addEventListener("loadedmetadata", applyResumePosition, { once: true });
    }

    const saveTimer = window.setInterval(savePosition, 2000);

    return () => {
      savePosition();
      window.clearInterval(saveTimer);
      if (swapTimer !== undefined) window.clearTimeout(swapTimer);
      for (const { video, onTimeUpdate, onEnded } of handlers) {
        video.removeEventListener("timeupdate", onTimeUpdate);
        video.removeEventListener("ended", onEnded);
      }
    };
  }, [reducedMotion]);

  return (
    <div
      aria-hidden="true"
      className="pointer-events-none absolute inset-0 overflow-hidden bg-[#02040a]"
    >
      <Image
        src="/auth/aurora-seamless-poster.png"
        alt=""
        fill
        priority
        sizes="100vw"
        className="object-cover"
      />
      {!reducedMotion && (
        <>
          <video
            ref={firstVideoRef}
            className="absolute inset-0 h-full w-full object-cover transition-opacity duration-1000"
            autoPlay
            muted
            playsInline
            preload="metadata"
            poster="/auth/aurora-seamless-poster.png"
          >
            <source src="/auth/aurora-seamless.mp4" type="video/mp4" />
          </video>
          <video
            ref={secondVideoRef}
            className="absolute inset-0 h-full w-full object-cover opacity-0 transition-opacity duration-1000"
            muted
            playsInline
            preload="metadata"
            poster="/auth/aurora-seamless-poster.png"
          >
            <source src="/auth/aurora-seamless.mp4" type="video/mp4" />
          </video>
        </>
      )}
      <div className="absolute inset-0 bg-[#02040a]/35" />
      <div className="absolute inset-0 bg-gradient-to-b from-[#02040a]/70 via-transparent to-[#02040a]/80" />
    </div>
  );
}
