"use client";

import type React from "react";
import { useEffect, useRef, useState } from "react";
import {
  Check,
  Loader2,
  Mail,
  Pencil,
  Plus,
  Send,
  X,
} from "lucide-react";

import { RaisedButton } from "@/components/ui/raised-button";
import { cn } from "@/lib/utils";

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function isValidEmailAddress(value: string): boolean {
  return EMAIL_PATTERN.test(value.trim());
}

export interface EmailData {
  to: string[];
  subject: string;
  body: string;
  draft_id?: string;
  thread_id?: string;
  bcc?: string[];
  cc?: string[];
  is_html?: boolean;
  recipientQuery?: string;
}

export interface EmailComposeCardProps {
  emailData?: EmailData;
  subject?: string;
  body?: string;
  recipients?: string[];
  mode?: "view" | "edit";
  recipientQuery?: string;
  onSubjectChange?: (value: string) => void;
  onBodyChange?: (value: string) => void;
  onRecipientsChange?: (recipients: string[]) => void;
  onSend?: (data: EmailData) => void | Promise<void>;
  onCancel?: () => void;
  isSending?: boolean;
  className?: string;
}

interface RecipientSelectionModalProps {
  isOpen: boolean;
  onClose: () => void;
  onConfirm: () => void;
  suggestions: string[];
  selectedEmails: string[];
  setSelectedEmails: React.Dispatch<React.SetStateAction<string[]>>;
  customEmailInput: string;
  setCustomEmailInput: React.Dispatch<React.SetStateAction<string>>;
  customEmailError: string;
  setCustomEmailError: React.Dispatch<React.SetStateAction<string>>;
  handleAddCustomEmail: () => void;
}

function RecipientSelectionModal({
  isOpen,
  onClose,
  onConfirm,
  suggestions,
  selectedEmails,
  setSelectedEmails,
  customEmailInput,
  setCustomEmailInput,
  customEmailError,
  setCustomEmailError,
  handleAddCustomEmail,
}: RecipientSelectionModalProps) {
  if (!isOpen) return null;

  const handleSuggestionToggle = (email: string) => {
    setSelectedEmails((prev) =>
      prev.includes(email)
        ? prev.filter((item) => item !== email)
        : [...prev, email],
    );
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter") {
      e.preventDefault();
      handleAddCustomEmail();
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="Select email recipients"
    >
      <div className="w-full max-w-sm rounded-2xl border border-slate-900/12 bg-white/95 p-5 shadow-2xl backdrop-blur-md dark:border-white/12 dark:bg-zinc-900/95">
        <div className="flex items-center justify-between">
          <h4 className="text-sm font-semibold text-slate-900 dark:text-zinc-100">
            Email Recipients
          </h4>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-500 transition-colors hover:bg-slate-900/5 hover:text-slate-800 dark:text-zinc-400 dark:hover:bg-white/10 dark:hover:text-zinc-100"
            aria-label="Close recipient modal"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {suggestions.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-2">
            {suggestions.map((email) => {
              const active = selectedEmails.includes(email);
              return (
                <button
                  key={email}
                  type="button"
                  onClick={() => handleSuggestionToggle(email)}
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors",
                    active
                      ? "border-sky-500/40 bg-sky-500/15 text-sky-700 dark:border-sky-400/40 dark:bg-sky-500/20 dark:text-sky-300"
                      : "border-slate-900/10 bg-slate-100 text-slate-700 hover:bg-slate-200 dark:border-white/10 dark:bg-zinc-800 dark:text-zinc-300 dark:hover:bg-zinc-700",
                  )}
                >
                  <span>{email}</span>
                  {active && <X className="h-3 w-3" />}
                </button>
              );
            })}
          </div>
        )}

        <hr className="my-3.5 border-slate-900/10 dark:border-white/10" />

        <div className="flex items-start gap-2">
          <div className="flex-1">
            <input
              type="email"
              placeholder="Add email..."
              value={customEmailInput}
              onChange={(e) => {
                setCustomEmailInput(e.target.value);
                setCustomEmailError("");
              }}
              onKeyDown={handleKeyDown}
              className={cn(
                "w-full rounded-xl border bg-surface-0/85 px-3 py-2 text-xs text-slate-900 outline-none transition-colors placeholder:text-slate-400 dark:bg-zinc-950/60 dark:text-zinc-100 dark:placeholder:text-zinc-500",
                customEmailError
                  ? "border-rose-500 focus:border-rose-500"
                  : "border-slate-900/15 focus:border-sky-500 dark:border-white/15 dark:focus:border-sky-400",
              )}
            />
            {customEmailError && (
              <p className="mt-1 text-[11px] font-medium text-rose-600 dark:text-rose-400">
                {customEmailError}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={handleAddCustomEmail}
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-sky-600 text-white transition-colors hover:bg-sky-500 dark:bg-sky-500 dark:hover:bg-sky-400"
            aria-label="Add recipient email"
          >
            <Plus className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-4 flex justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg px-3 py-1.5 text-xs font-medium text-slate-600 transition-colors hover:bg-slate-900/5 dark:text-zinc-300 dark:hover:bg-white/10"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={selectedEmails.length === 0}
            className="rounded-lg bg-sky-600 px-3.5 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-sky-500 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-sky-500 dark:hover:bg-sky-400"
          >
            Done ({selectedEmails.length})
          </button>
        </div>
      </div>
    </div>
  );
}

export function EmailComposeCard({
  emailData,
  subject,
  body,
  recipients,
  mode = "view",
  recipientQuery,
  onSubjectChange,
  onBodyChange,
  onRecipientsChange,
  onSend,
  onCancel,
  isSending: controlledIsSending,
  className,
}: EmailComposeCardProps) {
  const initialData: EmailData = emailData ?? {
    to: recipients ?? [],
    subject: subject ?? "",
    body: body ?? "",
    recipientQuery,
  };

  const [isRecipientModalOpen, setIsRecipientModalOpen] = useState(false);
  const [internalSending, setInternalSending] = useState(false);
  const [sentSuccess, setSentSuccess] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);

  const [isEditingSubject, setIsEditingSubject] = useState(mode === "edit");
  const [isEditingBody, setIsEditingBody] = useState(mode === "edit");

  const [editData, setEditData] = useState<EmailData>(initialData);
  const [suggestions, setSuggestions] = useState<string[]>(initialData.to || []);
  const [selectedEmails, setSelectedEmails] = useState<string[]>(
    (initialData.to || []).filter((item) => isValidEmailAddress(item)),
  );

  const [customEmailInput, setCustomEmailInput] = useState("");
  const [customEmailError, setCustomEmailError] = useState("");

  const subjectInputRef = useRef<HTMLInputElement>(null);
  const bodyInputRef = useRef<HTMLTextAreaElement>(null);

  const isSending = controlledIsSending ?? internalSending;

  useEffect(() => {
    if (isEditingSubject && subjectInputRef.current) {
      subjectInputRef.current.focus();
    }
  }, [isEditingSubject]);

  useEffect(() => {
    if (isEditingBody && bodyInputRef.current) {
      bodyInputRef.current.focus();
    }
  }, [isEditingBody]);

  const validateForm = (): boolean => {
    if (
      selectedEmails.length === 0 ||
      selectedEmails.some((email) => !isValidEmailAddress(email))
    ) {
      setValidationError("At least one valid recipient email is required.");
      return false;
    }
    const trimmedSubject = editData.subject.trim();
    if (!trimmedSubject || trimmedSubject.length > 200) {
      setValidationError("Subject is required and must be under 200 characters.");
      return false;
    }
    const trimmedBody = editData.body.trim();
    if (!trimmedBody || trimmedBody.length > 10000) {
      setValidationError("Email body is required.");
      return false;
    }
    setValidationError(null);
    return true;
  };

  const handleSend = async () => {
    if (!validateForm()) return;

    const payload: EmailData = {
      ...editData,
      to: selectedEmails,
    };

    setInternalSending(true);
    try {
      if (onSend) {
        await onSend(payload);
      }
      setSentSuccess(true);
    } catch (error) {
      setValidationError(
        error instanceof Error ? error.message : "Failed to send email.",
      );
    } finally {
      setInternalSending(false);
    }
  };

  const handleAddCustomEmail = () => {
    const trimmedEmail = customEmailInput.trim();
    if (!trimmedEmail) {
      setCustomEmailError("Please enter an email address");
      return;
    }
    if (!isValidEmailAddress(trimmedEmail)) {
      setCustomEmailError("Invalid email address");
      return;
    }
    if (selectedEmails.includes(trimmedEmail)) {
      setCustomEmailError("Email already selected");
      return;
    }

    const nextSelected = [...selectedEmails, trimmedEmail];
    setSelectedEmails(nextSelected);
    onRecipientsChange?.(nextSelected);

    if (!suggestions.includes(trimmedEmail)) {
      setSuggestions((prev) => [...prev, trimmedEmail]);
    }
    setCustomEmailInput("");
    setCustomEmailError("");
    setValidationError(null);
  };

  const handleConfirmRecipients = () => {
    setEditData((prev) => ({ ...prev, to: selectedEmails }));
    onRecipientsChange?.(selectedEmails);
    setIsRecipientModalOpen(false);
    setValidationError(null);
  };

  const handleRemoveRecipient = (email: string) => {
    const nextSelected = selectedEmails.filter((item) => item !== email);
    setSelectedEmails(nextSelected);
    setEditData((prev) => ({ ...prev, to: nextSelected }));
    onRecipientsChange?.(nextSelected);
  };

  return (
    <>
      <div
        className={cn(
          "w-full overflow-hidden rounded-3xl border border-slate-900/10 bg-surface-1/75 shadow-sm backdrop-blur-md dark:border-white/10 dark:bg-zinc-900/90",
          className,
        )}
      >
        <div className="flex items-center justify-between border-b border-slate-900/8 px-5 py-3 dark:border-white/8">
          <div className="flex items-center gap-2 text-slate-900 dark:text-zinc-100">
            <Mail className="h-4 w-4 text-sky-600 dark:text-sky-400" />
            <span className="text-sm font-semibold">
              {editData.draft_id ? "Email Draft" : "Compose Email"}
            </span>
            {editData.thread_id && (
              <span className="rounded-full bg-sky-500/15 px-2 py-0.5 text-[10px] font-semibold text-sky-700 dark:text-sky-300">
                Reply
              </span>
            )}
          </div>
          {(editData.recipientQuery ?? recipientQuery) && (
            <span className="max-w-[220px] truncate text-[11px] text-slate-500 dark:text-zinc-400">
              {editData.recipientQuery ?? recipientQuery}
            </span>
          )}
        </div>

        <div className="flex flex-col gap-1 px-5 py-3">
          {/* Recipients row */}
          <div className="flex items-start justify-between gap-2 text-sm">
            <span className="pt-1 text-xs font-medium text-slate-500 dark:text-zinc-400">
              To:
            </span>
            <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5">
              {selectedEmails.map((email) => (
                <span
                  key={email}
                  className="inline-flex items-center gap-1 rounded-full border border-slate-900/10 bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-800 dark:border-white/10 dark:bg-zinc-800 dark:text-zinc-200"
                >
                  <span>{email}</span>
                  <button
                    type="button"
                    onClick={() => handleRemoveRecipient(email)}
                    className="rounded-full p-0.5 text-slate-500 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-zinc-100"
                    aria-label={`Remove ${email}`}
                  >
                    <X className="h-3 w-3" />
                  </button>
                </span>
              ))}
              <button
                type="button"
                onClick={() => setIsRecipientModalOpen(true)}
                className="inline-flex items-center gap-1 rounded-full border border-dashed border-slate-900/20 px-2.5 py-0.5 text-xs font-medium text-slate-600 transition-colors hover:border-sky-500 hover:text-sky-600 dark:border-white/20 dark:text-zinc-300 dark:hover:border-sky-400 dark:hover:text-sky-300"
                aria-label={
                  selectedEmails.length === 0 ? "Add Recipients" : "Edit Recipients"
                }
              >
                <Pencil className="h-3 w-3" />
                <span>{selectedEmails.length === 0 ? "Add Recipients" : "Edit"}</span>
              </button>
            </div>
          </div>

          {editData.cc && editData.cc.length > 0 && (
            <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-zinc-400">
              <span>CC:</span>
              <span className="truncate text-slate-700 dark:text-zinc-300">
                {editData.cc.join(", ")}
              </span>
            </div>
          )}

          <div className="my-1.5 h-px bg-slate-900/8 dark:bg-white/8" />

          {/* Subject row */}
          <div className="flex items-center justify-between gap-2 text-sm">
            <div className="flex min-w-0 flex-1 items-center gap-2">
              <span className="shrink-0 text-xs font-medium text-slate-500 dark:text-zinc-400">
                Subject:
              </span>
              {isEditingSubject ? (
                <input
                  ref={subjectInputRef}
                  type="text"
                  value={editData.subject}
                  onChange={(e) => {
                    const nextValue = e.target.value;
                    setEditData((prev) => ({ ...prev, subject: nextValue }));
                    onSubjectChange?.(nextValue);
                  }}
                  onBlur={() => setIsEditingSubject(false)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") setIsEditingSubject(false);
                  }}
                  aria-label="Email subject"
                  className="w-full bg-transparent text-sm font-semibold text-slate-900 outline-none dark:text-zinc-100"
                />
              ) : (
                <span className="truncate font-semibold text-slate-900 dark:text-zinc-100">
                  {editData.subject || "(No subject)"}
                </span>
              )}
            </div>
            <button
              type="button"
              onClick={() => setIsEditingSubject((prev) => !prev)}
              className="rounded-lg p-1.5 text-slate-500 transition-colors hover:bg-slate-900/5 hover:text-slate-800 dark:text-zinc-400 dark:hover:bg-white/10 dark:hover:text-zinc-100"
              aria-label={isEditingSubject ? "Save subject" : "Edit subject"}
            >
              {isEditingSubject ? (
                <Check className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
              ) : (
                <Pencil className="h-3.5 w-3.5" />
              )}
            </button>
          </div>

          <div className="my-1.5 h-px bg-slate-900/8 dark:bg-white/8" />

          {/* Body */}
          <div className="relative min-h-[140px]">
            <button
              type="button"
              onClick={() => setIsEditingBody((prev) => !prev)}
              className="absolute top-0 right-0 z-10 rounded-lg p-1.5 text-slate-500 transition-colors hover:bg-slate-900/5 hover:text-slate-800 dark:text-zinc-400 dark:hover:bg-white/10 dark:hover:text-zinc-100"
              aria-label={isEditingBody ? "Save body" : "Edit body"}
            >
              {isEditingBody ? (
                <Check className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
              ) : (
                <Pencil className="h-3.5 w-3.5" />
              )}
            </button>

            {isEditingBody ? (
              <textarea
                ref={bodyInputRef}
                rows={6}
                value={editData.body}
                onChange={(e) => {
                  const nextValue = e.target.value;
                  setEditData((prev) => ({ ...prev, body: nextValue }));
                  onBodyChange?.(nextValue);
                }}
                onBlur={() => setIsEditingBody(false)}
                aria-label="Email body"
                className="w-full resize-y bg-transparent pr-8 text-sm leading-relaxed text-slate-900 outline-none dark:text-zinc-200"
              />
            ) : (
              <div className="max-h-56 overflow-y-auto pr-8 text-sm leading-relaxed whitespace-pre-line text-slate-800 dark:text-zinc-200">
                {editData.body}
              </div>
            )}
          </div>

          {validationError && (
            <p
              role="alert"
              className="mt-1 text-xs font-medium text-rose-600 dark:text-rose-400"
            >
              {validationError}
            </p>
          )}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-slate-900/8 px-5 py-3 dark:border-white/8">
          {onCancel && (
            <button
              type="button"
              onClick={onCancel}
              className="rounded-full px-3.5 py-1.5 text-xs font-medium text-slate-600 transition-colors hover:bg-slate-900/5 dark:text-zinc-300 dark:hover:bg-white/10"
            >
              Cancel
            </button>
          )}
          <RaisedButton
            type="button"
            size="sm"
            color="#0284c7"
            onClick={handleSend}
            disabled={isSending || selectedEmails.length === 0 || sentSuccess}
            className="rounded-full px-4 py-1.5 text-xs font-semibold before:rounded-full"
          >
            {isSending ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                <span>Sending...</span>
              </>
            ) : sentSuccess ? (
              <>
                <Check className="h-3.5 w-3.5" />
                <span>Sent</span>
              </>
            ) : (
              <>
                <Send className="h-3.5 w-3.5" />
                <span>{editData.draft_id ? "Send Draft" : "Send"}</span>
              </>
            )}
          </RaisedButton>
        </div>
      </div>

      <RecipientSelectionModal
        isOpen={isRecipientModalOpen}
        onClose={() => setIsRecipientModalOpen(false)}
        onConfirm={handleConfirmRecipients}
        suggestions={suggestions}
        selectedEmails={selectedEmails}
        setSelectedEmails={setSelectedEmails}
        customEmailInput={customEmailInput}
        setCustomEmailInput={setCustomEmailInput}
        customEmailError={customEmailError}
        setCustomEmailError={setCustomEmailError}
        handleAddCustomEmail={handleAddCustomEmail}
      />
    </>
  );
}
