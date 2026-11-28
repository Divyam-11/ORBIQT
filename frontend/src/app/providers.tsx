"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { MissionConfigProvider } from "@/lib/mission/MissionConfigProvider";
import { FirebaseAccountProvider } from "@/components/NavAccount";

export default function Providers({ children }: { children: ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            retry: 1,
            refetchOnWindowFocus: false,
          },
        },
      }),
  );

  return (
    <QueryClientProvider client={queryClient}>
      <FirebaseAccountProvider>
        <MissionConfigProvider>{children}</MissionConfigProvider>
      </FirebaseAccountProvider>
    </QueryClientProvider>
  );
}
