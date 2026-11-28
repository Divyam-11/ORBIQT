import type { Metadata } from "next";
import MyMissionsClient from "./MyMissionsClient";

export const metadata: Metadata = { title: "My Missions — ORBIQT" };

export default function MyMissionsPage() {
  return <MyMissionsClient />;
}
