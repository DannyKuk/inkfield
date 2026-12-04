import type { Metadata } from "next";
import { UsagePage } from "@/components/usage-page";

export const metadata: Metadata = { title: "Model usage", robots: { index: false, follow: false } };

export default function Usage() {
  return <UsagePage />;
}
