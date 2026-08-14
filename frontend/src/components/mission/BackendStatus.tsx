"use client";

import { CircleAlert, CircleCheck, LoaderCircle, Radio } from "lucide-react";
import { useQuery } from "@tanstack/react-query";

import { fetchSatellites } from "@/lib/api/client";

export default function BackendStatus() {
  const query = useQuery({
    queryKey: ["satellites"],
    queryFn: ({ signal }) => fetchSatellites(signal),
    staleTime: Number.POSITIVE_INFINITY,
    gcTime: 1000 * 60 * 60,
  });

  if (query.isLoading) {
    return <span className="backend-status backend-status-loading"><LoaderCircle className="spin" size={14} /> Connecting</span>;
  }
  if (query.isError) {
    return <span className="backend-status backend-status-error"><CircleAlert size={14} /> Offline</span>;
  }
  if ((query.data?.satellites.length ?? 0) <= 2) {
    return <span className="backend-status backend-status-warn"><Radio size={14} /> Degraded TLE data</span>;
  }
  return <span className="backend-status backend-status-ok"><CircleCheck size={14} /> Engine connected</span>;
}
