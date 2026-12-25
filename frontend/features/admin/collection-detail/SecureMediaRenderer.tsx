"use client";

/* This legacy encrypted collection surface consumes versioned API payloads. */
/* eslint-disable @typescript-eslint/no-explicit-any */
/* Encrypted media blob URLs cannot safely use Next's remote image optimizer. */
/* eslint-disable @next/next/no-img-element */

import { useEffect, useState } from "react";
import { File as FileIcon, Lock, Paperclip } from "lucide-react";
import { fetchWithAuth } from "@/lib/api";
import { decryptFile, decryptMessage } from "@/lib/crypto/crypto";
import { WaveformAudioPlayer } from "./WaveformAudioPlayer";

export function SecureMediaRenderer({
  collectionId,
  msg,
  cryptoKey,
  onPreview,
}: {
  collectionId: string;
  msg: any;
  cryptoKey: CryptoKey | null;
  onPreview: (url: string, filename: string, mimeType: string) => void;
}) {
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [decryptedFilename, setDecryptedFilename] = useState("Secure File");
  const [decryptedCaption, setDecryptedCaption] = useState<string | null>(null);

  useEffect(() => {
    let isMounted = true;
    if (!cryptoKey || !msg.message) return;

    let objectUrl: string | null = null;
    const loadMedia = async () => {
      try {
        let decryptedText = msg.message;
        if (decryptedText.includes("ciphertext") && cryptoKey) {
          decryptedText = await decryptMessage(decryptedText, cryptoKey);
        }
        const metadata = JSON.parse(decryptedText);
        const { media_id, filename, mime_type, iv, caption } = metadata;

        if (isMounted) {
          setDecryptedFilename(filename);
          if (caption) {
            setDecryptedCaption(caption);
          }
        }

        const res = await fetchWithAuth(
          `/collections/${collectionId}/chats/media/${media_id}/${filename}`,
        );
        if (!res.ok) throw new Error("Fetch media failed");
        const buffer = await res.arrayBuffer();

        const decryptedBlob = await decryptFile(buffer, iv, mime_type, cryptoKey);
        const url = URL.createObjectURL(decryptedBlob);
        if (!isMounted) {
          URL.revokeObjectURL(url);
          return;
        }
        objectUrl = url;
        if (isMounted) {
          setBlobUrl(url);
          setLoading(false);
        }
      } catch (err) {
        console.error("Failed to decrypt/load media:", err);
        if (isMounted) {
          setError(true);
          setLoading(false);
        }
      }
    };

    void loadMedia();
    return () => {
      isMounted = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [collectionId, msg.message, cryptoKey]);

  if (loading) {
    return (
      <div className="bg-foreground/5 flex animate-pulse items-center gap-2 rounded-xl p-2">
        <Paperclip size={14} className="animate-spin text-amber-500" />
        <span className="text-[10px] text-slate-500">Decrypting media...</span>
      </div>
    );
  }

  if (error || !blobUrl) {
    return (
      <div className="flex items-center gap-2 rounded-xl border border-red-500/20 bg-red-500/10 p-2">
        <Lock size={14} className="text-red-400" />
        <span className="text-[10px] text-red-400">Decryption failed</span>
      </div>
    );
  }

  const isImage =
    msg.media_mime_type?.startsWith("image/") || msg.media_mime_type === "image/svg+xml";
  const isAudio = msg.media_mime_type?.startsWith("audio/");

  if (isImage) {
    return (
      <div className="flex flex-col gap-1.5">
        <div
          onClick={() => onPreview(blobUrl, decryptedFilename, msg.media_mime_type || "image/png")}
          className="border-foreground/5 group relative cursor-pointer overflow-hidden rounded-lg border transition hover:opacity-90"
        >
          <img
            src={blobUrl}
            alt="Secure upload"
            className="max-h-[12rem] max-w-full object-cover"
          />
          <div className="absolute inset-0 flex items-center justify-center bg-black/40 opacity-0 transition group-hover:opacity-100">
            <span className="text-[10px] font-bold tracking-wider text-white uppercase">
              Preview Image
            </span>
          </div>
        </div>
        {decryptedCaption && (
          <p className="text-foreground/90 text-[11px] leading-relaxed font-normal break-words whitespace-pre-wrap select-text">
            {decryptedCaption}
          </p>
        )}
      </div>
    );
  }

  if (isAudio) {
    return (
      <div className="flex flex-col gap-1.5">
        <div className="py-1">
          <WaveformAudioPlayer
            src={blobUrl}
            onPreviewClick={() =>
              onPreview(blobUrl, decryptedFilename, msg.media_mime_type || "audio/mp3")
            }
          />
        </div>
        {decryptedCaption && (
          <p className="text-foreground/90 text-[11px] leading-relaxed font-normal break-words whitespace-pre-wrap select-text">
            {decryptedCaption}
          </p>
        )}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-1.5">
      <div
        onClick={() =>
          onPreview(blobUrl, decryptedFilename, msg.media_mime_type || "application/octet-stream")
        }
        className="bg-foreground/5 border-foreground/5 hover:bg-foreground/10 flex cursor-pointer items-center justify-between gap-2.5 rounded-xl border p-2.5 transition"
      >
        <div className="flex min-w-0 items-center gap-2.5">
          <FileIcon size={16} className="shrink-0 text-amber-500" />
          <div className="min-w-0">
            <p className="text-foreground truncate text-[11px] font-semibold">
              {decryptedFilename}
            </p>
            <p className="mt-0.5 text-[9px] tracking-widest text-slate-500 uppercase">
              Secure Document
            </p>
          </div>
        </div>
        <span className="shrink-0 rounded-md bg-amber-500/10 px-2 py-0.5 text-[9px] font-bold text-amber-500 uppercase">
          Preview
        </span>
      </div>
      {decryptedCaption && (
        <p className="text-foreground/90 text-[11px] leading-relaxed font-normal break-words whitespace-pre-wrap select-text">
          {decryptedCaption}
        </p>
      )}
    </div>
  );
}
