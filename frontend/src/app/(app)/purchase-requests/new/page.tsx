"use client";

import { PurchaseRequestForm } from "@/components/pr-form";
import { SessionGate } from "@/components/session";

export default function NewPurchaseRequestPage() {
  return <SessionGate><PurchaseRequestForm /></SessionGate>;
}
