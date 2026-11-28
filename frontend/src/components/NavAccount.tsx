"use client";

import { FirebaseError } from "firebase/app";
import { GoogleAuthProvider, onAuthStateChanged, signInWithPopup, signOut, type Auth, type User } from "firebase/auth";
import { ChevronDown, FolderOpen, LogOut } from "lucide-react";
import Link from "next/link";
import { createContext, useContext, useEffect, useId, useRef, useState, type ReactNode } from "react";
import SpecularButton from "@/components/SpecularButton";
import { getFirebaseAuth } from "@/lib/firebase/auth";
import styles from "./NavAccount.module.css";

function accountError(error: unknown, signingOut: boolean) {
  if (error instanceof FirebaseError) {
    switch (error.code) {
      case "auth/unauthorized-domain":
        return "This hostname needs to be added to Firebase Authentication’s authorized domains.";
      case "auth/operation-not-allowed":
        return "Enable Google as a sign-in provider in Firebase Authentication.";
      case "auth/configuration-not-found":
        return "Set up Authentication and enable Google sign-in in the Firebase console.";
      case "auth/popup-blocked":
        return "Allow pop-ups for this site and try again.";
      case "auth/network-request-failed":
        return "Could not reach Firebase. Check your connection and try again.";
    }
  }
  return signingOut ? "Could not sign out. Try again." : "Could not sign in with Google. Try again.";
}

function useAccountState() {
  const [auth, setAuth] = useState<Auth | null | undefined>(undefined);
  const [user, setUser] = useState<User | null | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let unsubscribe: (() => void) | undefined;
    let active = true;

    Promise.resolve().then(() => {
      if (!active) return;
      try {
        const instance = getFirebaseAuth();
        setAuth(instance);
        if (!instance) {
          setUser(null);
          return;
        }
        unsubscribe = onAuthStateChanged(instance, setUser, () => {
          setError("Could not restore your sign-in session. Reload and try again.");
          setAuth(null);
          setUser(null);
        });
      } catch {
        setError("Could not initialize Firebase sign-in. Check the local Firebase configuration.");
        setAuth(null);
        setUser(null);
      }
    });

    return () => {
      active = false;
      unsubscribe?.();
    };
  }, []);

  async function toggleAccount() {
    if (!auth || user === undefined || busy) return;

    setBusy(true);
    setError(null);
    try {
      if (user) {
        await signOut(auth);
      } else {
        const provider = new GoogleAuthProvider();
        provider.setCustomParameters({ prompt: "select_account" });
        await signInWithPopup(auth, provider);
      }
    } catch (cause) {
      if (!(cause instanceof FirebaseError && cause.code === "auth/popup-closed-by-user")) {
        setError(accountError(cause, Boolean(user)));
      }
    } finally {
      setBusy(false);
    }
  }

  return { auth, user, busy, error, toggleAccount };
}

const AccountContext = createContext<ReturnType<typeof useAccountState> | null>(null);

export function FirebaseAccountProvider({ children }: { children: ReactNode }) {
  return <AccountContext.Provider value={useAccountState()}>{children}</AccountContext.Provider>;
}

export function useNavAccount() {
  const account = useContext(AccountContext);
  if (!account) throw new Error("useNavAccount requires FirebaseAccountProvider.");
  return account;
}

function SignedInAccount({ user, busy, error, onSignOut, onNavigate }: {
  user: User;
  busy: boolean;
  error: string | null;
  onSignOut: () => Promise<void>;
  onNavigate: () => void;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const panelId = useId();
  const name = user.displayName?.trim() || user.email || "Account";
  const initials = name.split(/\s+/).slice(0, 2).map((part) => Array.from(part)[0]).join("").toUpperCase();

  useEffect(() => {
    if (!open) return;

    function dismissOutside(event: PointerEvent) {
      if (event.target instanceof Node && !root.current?.contains(event.target)) setOpen(false);
    }

    document.addEventListener("pointerdown", dismissOutside);
    return () => document.removeEventListener("pointerdown", dismissOutside);
  }, [open]);

  return (
    <div
      className={styles.account}
      ref={root}
      onBlur={(event) => {
        if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
      onKeyDown={(event) => {
        if (event.key !== "Escape" || !open) return;
        event.stopPropagation();
        setOpen(false);
        trigger.current?.focus();
      }}
    >
      <button
        ref={trigger}
        type="button"
        className={styles.trigger}
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((wasOpen) => !wasOpen)}
      >
        <span className={styles.initials} aria-hidden="true">{initials}</span>
        <span className={styles.name}>{name}</span>
        <ChevronDown className={styles.chevron} size={14} aria-hidden="true" />
      </button>

      <div className={styles.panel} id={panelId} hidden={!open}>
        <div className={styles.identity}>
          <p className={styles.displayName}>{name}</p>
          {user.email && user.email !== name && <p className={styles.email}>{user.email}</p>}
        </div>
        <Link href="/my-missions" className={styles.signOut} onClick={() => { setOpen(false); onNavigate(); }}>
          <FolderOpen size={15} aria-hidden="true" />
          My Missions
        </Link>
        <button
          type="button"
          className={styles.signOut}
          aria-disabled={busy}
          onClick={() => { if (!busy) void onSignOut(); }}
        >
          <LogOut size={15} aria-hidden="true" />
          {busy ? "Signing out…" : "Sign out"}
        </button>
        {error && <p className={styles.panelError} role="alert">{error}</p>}
      </div>
    </div>
  );
}

export default function NavAccount({ account, onNavigate }: {
  account: ReturnType<typeof useNavAccount>;
  onNavigate: () => void;
}) {
  const { auth, user, busy, error, toggleAccount } = account;
  if (user) return <SignedInAccount key={user.uid} user={user} busy={busy} error={error} onSignOut={toggleAccount} onNavigate={onNavigate} />;

  return (
    <div className={styles.account}>
      <SpecularButton
        size="sm"
        className="nav-specular nav-specular-signin"
        tint="#ffffff"
        tintOpacity={0.14}
        blur={10}
        lineColor="#f2791b"
        baseColor="#4b4f4c"
        intensity={1.1}
        disabled={!auth || user === undefined || busy}
        onClick={() => void toggleAccount()}
      >
        {auth === null && !error ? "Sign-in unavailable"
          : busy ? "Signing in…"
          : "Sign in with Google"}
      </SpecularButton>
      {error && <p className={styles.error} role="alert">{error}</p>}
    </div>
  );
}
