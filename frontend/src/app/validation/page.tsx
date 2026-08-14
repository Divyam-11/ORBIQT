import type { Metadata } from "next";
import ValidationPageClient from "@/components/validation/ValidationPageClient";
import "./validation.css";

export const metadata: Metadata = { title: "Model Validation — ORBIQT", description: "Compare historical satellite pass truth with ORBIQT model rankings." };

export default function ValidationPage() { return <ValidationPageClient />; }
