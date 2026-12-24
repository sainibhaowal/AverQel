"use client";

import React from "react";
import { Renderer } from "@openuidev/react-lang";
import { ThemeProvider } from "@openuidev/react-ui";
import {
  BriefingActionsProvider,
  briefingOpenUILibrary,
  type BriefingEmailActionPayload,
} from "./library";
import "./openui-theme.css";

export interface BriefingOpenUIRendererProps {
  response: string;
  isStreaming: boolean;
  onEmailToTodo?: (email: BriefingEmailActionPayload) => Promise<void> | void;
  onError?: (errors: Array<{ message?: string }>) => void;
}

export function BriefingOpenUIRenderer({
  response,
  isStreaming,
  onEmailToTodo,
  onError,
}: BriefingOpenUIRendererProps) {
  return (
    <div className="openui-briefing-scope" data-testid="briefing-openui-renderer">
      <ThemeProvider mode="light">
        <BriefingActionsProvider value={{ onEmailToTodo }}>
          <Renderer
            response={response}
            library={briefingOpenUILibrary}
            isStreaming={isStreaming}
            onError={
              onError
                ? (errors) => onError(errors.map((e) => ({ message: e.message })))
                : undefined
            }
          />
        </BriefingActionsProvider>
      </ThemeProvider>
    </div>
  );
}
