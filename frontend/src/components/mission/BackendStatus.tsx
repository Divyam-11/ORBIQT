"use client";

import { CircleAlert, CircleCheck, LoaderCircle, Radio } from "lucide-react";
import { useQuery } from "@tanstack/react-query";

import { fetchSatellites } from "@/lib/api/client";

export default function BackendStatus() {
  const query = useQuery({
    queryKey: ["satellites"],
    queryFn: ({ signal }) => fetchSatellites(signal),
    staleTime: 30_000,
    refetchInterval: 60_000,
    gcTime: 1000 * 60 * 60,
  });

  if (query.isLoading) {
    return <span className="backend-status backend-status-loading"><LoaderCircle className="spin" size={14} /> Connecting</span>;
  }
  if (query.isError) {
    return <span className="backend-status backend-status-error"><CircleAlert size={14} /> Offline</span>;
  }
  // The backend computes TLE freshness; roster size says nothing about health.
  if (query.data?.degraded === true) {
    return <span className="backend-status backend-status-warn"><Radio size={14} /> Degraded TLE data</span>;
  }
  if (query.data?.degraded !== false) {
    return <span className="backend-status backend-status-warn"><CircleAlert size={14} /> TLE status unavailable</span>;
  }
  return <span className="backend-status backend-status-ok"><CircleCheck size={14} /> Engine connected</span>;
}
