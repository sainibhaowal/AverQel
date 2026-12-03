"use client";

import type { ComponentProps } from "react";
import ProviderDeleteDialog from "@/components/providers/ProviderDeleteDialog";

export default function ProviderDisableDialog(props: ComponentProps<typeof ProviderDeleteDialog>) {
  return <ProviderDeleteDialog {...props} />;
}
