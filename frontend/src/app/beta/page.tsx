import { redirect } from "next/navigation";

/** The beta scroll experience is the landing page now; keep the old URL working. */
export default function BetaPage() {
  redirect("/");
}
