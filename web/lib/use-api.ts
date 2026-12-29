"use client";

import { useMemo } from "react";

import { createApiClient, type ApiClient } from "@/lib/api-client";
import { ConfigurationError } from "@/lib/security";

export interface ApiHandle {
  client: ApiClient | null;
  configurationError: string | null;
}

export function useApi(): ApiHandle {
  return useMemo(() => {
    try {
      const client = createApiClient({
        baseUrl: process.env.NEXT_PUBLIC_LEXGROUND_API_BASE_URL,
      });
      return { client, configurationError: null };
    } catch (error) {
      if (error instanceof ConfigurationError) {
        return { client: null, configurationError: error.message };
      }
      return {
        client: null,
        configurationError: "The local API configuration is invalid.",
      };
    }
  }, []);
}
