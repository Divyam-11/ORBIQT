"use client";

import { X } from "lucide-react";
import { useEffect } from "react";

import MissionConfigForm from "@/components/mission/MissionConfigForm";
import { useMissionConfig } from "@/lib/mission/MissionConfigProvider";

type MissionConfigDialogProps = {
  open: boolean;
  onClose: () => void;
};

export default function MissionConfigDialog({ open, onClose }: MissionConfigDialogProps) {
  const { config, setConfig } = useMissionConfig();

  useEffect(() => {
    if (!open) return;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", closeOnEscape);
    return () => document.removeEventListener("keydown", closeOnEscape);
  }, [onClose, open]);

  if (!open) return null;

  return (
    <div className="config-dialog-backdrop" role="presentation" onMouseDown={(event) => { if (event.currentTarget === event.target) onClose(); }}>
      <section className="config-dialog" role="dialog" aria-modal="true" aria-labelledby="config-dialog-title">
        <div className="config-dialog-head">
          <div><div className="eyebrow">MISSION CONFIGURATION</div><h2 id="config-dialog-title">Tune the link budget.</h2></div>
          <button className="icon-control" type="button" onClick={onClose} aria-label="Close configuration"><X size={18} /></button>
        </div>
        <MissionConfigForm
          initialConfig={config}
          onSubmit={(nextConfig) => { setConfig(nextConfig); onClose(); }}
          onCancel={onClose}
          submitLabel="Apply configuration"
          autoFocus
        />
      </section>
    </div>
  );
}
