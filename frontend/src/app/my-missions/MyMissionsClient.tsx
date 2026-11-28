"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FirebaseError } from "firebase/app";
import { ArrowUpRight, Bookmark, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { useNavAccount } from "@/components/NavAccount";
import { deleteMissionPreset, listMissionPresets, saveMissionPreset } from "@/lib/firebase/missionPresets";
import { useMissionConfig } from "@/lib/mission/MissionConfigProvider";
import styles from "./MyMissions.module.css";

function errorMessage(error: unknown) {
  if (error instanceof FirebaseError) {
    if (error.code === "permission-denied") return "Firestore denied access. Check that the ORBIQT preset rules are published for this project.";
    if (error.code === "not-found" || error.code === "failed-precondition") return "The mission database is unavailable. Check the default Firestore database in Firebase.";
  }
  return "Could not reach your saved presets. Try again.";
}

function Presets({ uid }: { uid: string }) {
  const { config, setConfig } = useMissionConfig();
  const router = useRouter();
  const queryClient = useQueryClient();
  const queryKey = ["mission-presets", uid] as const;
  const [name, setName] = useState("");
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const presets = useQuery({ queryKey, queryFn: () => listMissionPresets(uid), gcTime: 0, retry: false });
  const save = useMutation({
    mutationFn: (title: string) => saveMissionPreset(uid, title, config),
    onSuccess: () => {
      setName("");
      return queryClient.invalidateQueries({ queryKey });
    },
  });
  const remove = useMutation({
    mutationFn: (id: string) => deleteMissionPreset(uid, id),
    onSuccess: () => {
      setConfirmDelete(null);
      return queryClient.invalidateQueries({ queryKey });
    },
  });

  function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!save.isPending && name.trim()) save.mutate(name.trim());
  }

  return (
    <>
      <section className={styles.panel} aria-labelledby="save-preset-title">
        <h2 id="save-preset-title">Save current setup</h2>
        <p className={styles.muted}>{config.satellite_name} · {config.station_id.toUpperCase()} · {config.freq_ghz} GHz</p>
        <form className={styles.form} onSubmit={handleSave}>
          <label htmlFor="preset-name">Preset name</label>
          <div className={styles.controls}>
            <input id="preset-name" value={name} maxLength={80} required placeholder="e.g. ISS at KMITL" onChange={(event) => setName(event.target.value)} />
            <button className={styles.action} type="submit" disabled={!name.trim() || save.isPending}><Plus size={16} aria-hidden="true" />{save.isPending ? "Saving…" : "Save preset"}</button>
          </div>
        </form>
        {save.isError && <p className={styles.error} role="alert">{errorMessage(save.error)}</p>}
        {save.isSuccess && <p className={styles.muted} role="status">Preset saved.</p>}
      </section>

      <section className={styles.panel} aria-labelledby="saved-presets-title">
        <h2 id="saved-presets-title">Saved presets</h2>
        {presets.isPending && <p className={styles.muted} role="status">Loading your presets…</p>}
        {presets.isError && (
          <div className={styles.controls}>
            <p className={styles.error} role="alert">{errorMessage(presets.error)}</p>
            <button className={styles.secondary} type="button" onClick={() => void presets.refetch()}>Retry</button>
          </div>
        )}
        {presets.isSuccess && presets.data.length === 0 && <p className={styles.muted}>You haven’t saved any presets yet.</p>}
        {remove.isError && <p className={styles.error} role="alert">{errorMessage(remove.error)}</p>}
        {presets.data?.length ? (
          <ul className={styles.list}>
            {presets.data.map((preset) => (
              <li className={styles.item} key={preset.id}>
                <div>
                  <h3>{preset.name}</h3>
                  <p className={styles.muted}>{preset.config.satellite_name} · {preset.config.station_id.toUpperCase()} · {preset.config.freq_ghz} GHz</p>
                </div>
                <div className={styles.controls}>
                  <button className={styles.secondary} type="button" onClick={() => { setConfig(preset.config); router.push("/simulator"); }}>Open in simulator <ArrowUpRight size={15} aria-hidden="true" /></button>
                  {confirmDelete === preset.id ? (
                    <>
                      <button className={styles.secondary} type="button" disabled={remove.isPending} onClick={() => remove.mutate(preset.id)}>{remove.isPending ? "Removing…" : "Confirm remove"}</button>
                      <button className={styles.secondary} type="button" disabled={remove.isPending} onClick={() => setConfirmDelete(null)}>Cancel</button>
                    </>
                  ) : <button className={styles.secondary} type="button" disabled={remove.isPending} onClick={() => setConfirmDelete(preset.id)}>Remove</button>}
                </div>
              </li>
            ))}
          </ul>
        ) : null}
      </section>
    </>
  );
}

export default function MyMissionsClient() {
  const { user, auth, busy, error, toggleAccount } = useNavAccount();

  return (
    <main className={`orbiqt-page ${styles.page}`}>
      <div className={`site-shell ${styles.content}`}>
        <header className={styles.header}>
          <div>
            <h1><Bookmark aria-hidden="true" /> My Missions</h1>
            <p className={styles.muted}>Save and reopen your simulator presets.</p>
          </div>
          <Link className={styles.secondary} href="/simulator">Simulator <ArrowUpRight size={15} aria-hidden="true" /></Link>
        </header>
        {user ? <Presets key={user.uid} uid={user.uid} /> : (
          <section className={styles.panel}>
            <p className={styles.muted} role="status">{user === undefined ? "Checking your session…" : "Sign in to access your private presets."}</p>
            <button className={styles.action} type="button" disabled={!auth || user === undefined || busy} onClick={() => void toggleAccount()}>{busy ? "Signing in…" : "Sign in with Google"}</button>
            {error && <p className={styles.error} role="alert">{error}</p>}
          </section>
        )}
      </div>
    </main>
  );
}
