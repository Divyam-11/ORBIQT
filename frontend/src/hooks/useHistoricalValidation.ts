"use client";

import { useCallback, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { simulateTestPass } from "@/lib/api/client";
import type { SimulateTestPassResponse } from "@/lib/api/types";

export function historicalValidationKey(passId: string) { return ["simulate-test-pass", "id", passId] as const; }

export function useHistoricalValidation() {
  const client = useQueryClient();
  const [randomNonce, setRandomNonce] = useState(0);
  const [randomLoading, setRandomLoading] = useState(false);
  const direct = useQuery<SimulateTestPassResponse>({ queryKey: historicalValidationKey(""), queryFn: () => Promise.reject(new Error("A pass ID is required.")), enabled: false });
  const replay = useCallback(async (passId: string) => client.fetchQuery({ queryKey: historicalValidationKey(passId), queryFn: ({ signal }) => simulateTestPass(passId, signal), staleTime: Infinity }), [client]);
  const random = useCallback(async () => {
    setRandomNonce((value) => value + 1);
    setRandomLoading(true);
    try {
      const result = await simulateTestPass();
      client.setQueryData(historicalValidationKey(result.pass_id), result);
      return result;
    } finally { setRandomLoading(false); }
  }, [client]);
  return { ...direct, replay, random, randomLoading, randomNonce };
}
