import Image from "next/image";
import { QUERY_MARK_SOURCE } from "@/lib/brand";

type QueryMarkProps = {
  size?: number;
  className?: string;
};

/** Shared Query mark for navigation and Grounded Query surfaces. */
export default function QueryMark({ size = 20, className }: QueryMarkProps) {
  return (
    <Image
      src={QUERY_MARK_SOURCE}
      alt=""
      aria-hidden="true"
      width={size}
      height={size}
      unoptimized
      className={`query-mark ${className ?? ""}`.trim()}
      style={{ width: size, height: size, display: "block", objectFit: "contain" }}
    />
  );
}
