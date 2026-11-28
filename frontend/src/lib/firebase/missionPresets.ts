import { addDoc, collection, deleteDoc, doc, getDocs, getFirestore, orderBy, query, serverTimestamp } from "firebase/firestore/lite";
import { LinkBudgetConfigSchema } from "@/lib/api/schemas";
import type { LinkBudgetConfig } from "@/lib/api/types";
import { getFirebaseAuth } from "@/lib/firebase/auth";

function presetsFor(uid: string) {
  const auth = getFirebaseAuth();
  if (!auth || auth.currentUser?.uid !== uid) throw new Error("Sign in to use mission presets.");
  return collection(getFirestore(auth.app), "orbiqtUsers", uid, "missionPresets");
}

export type MissionPreset = { id: string; name: string; config: LinkBudgetConfig };

export async function listMissionPresets(uid: string): Promise<MissionPreset[]> {
  const snapshot = await getDocs(query(presetsFor(uid), orderBy("createdAt", "desc")));
  return snapshot.docs.flatMap((entry) => {
    const { name, config } = entry.data();
    const parsed = LinkBudgetConfigSchema.safeParse(config);
    return typeof name === "string" && parsed.success ? [{ id: entry.id, name, config: parsed.data }] : [];
  });
}

export async function saveMissionPreset(uid: string, name: string, config: LinkBudgetConfig) {
  const title = name.trim();
  if (!title || title.length > 80) throw new Error("Enter a preset name between 1 and 80 characters.");
  await addDoc(presetsFor(uid), { name: title, config: LinkBudgetConfigSchema.parse(config), createdAt: serverTimestamp() });
}

export function deleteMissionPreset(uid: string, presetId: string) {
  return deleteDoc(doc(presetsFor(uid), presetId));
}
