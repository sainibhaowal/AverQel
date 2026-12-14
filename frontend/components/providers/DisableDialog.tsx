"use client";

import type { ComponentProps } from "react";
import DeleteDialog from "@/components/providers/DeleteDialog";

export default function DisableDialog(props: ComponentProps<typeof DeleteDialog>) {
  return <DeleteDialog {...props} />;
}
