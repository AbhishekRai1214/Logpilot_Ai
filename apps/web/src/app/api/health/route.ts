import { NextResponse } from "next/server";

interface SubsystemHealth {
  status: "healthy" | "degraded" | "unreachable";
  details?: Record<string, unknown>;
  error?: string;
  latencyMs?: number;
}

export async function GET() {
  const analyzerUrl =
    process.env.INTERNAL_ANALYZER_URL ||
    process.env.NEXT_PUBLIC_ANALYZER_URL ||
    "http://127.0.0.1:8000";

  let analyzerHealth: SubsystemHealth = {
    status: "unreachable",
  };

  const startTime = Date.now();

  try {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 3000);

    const res = await fetch(`${analyzerUrl}/api/v1/health`, {
      signal: controller.signal,
      cache: "no-store",
    });

    clearTimeout(timeoutId);
    const latencyMs = Date.now() - startTime;

    if (res.ok) {
      const data = await res.json();
      analyzerHealth = {
        status: "healthy",
        latencyMs,
        details: data,
      };
    } else {
      analyzerHealth = {
        status: "degraded",
        latencyMs,
        error: `HTTP ${res.status}: ${res.statusText}`,
      };
    }
  } catch (err: unknown) {
    const latencyMs = Date.now() - startTime;
    analyzerHealth = {
      status: "unreachable",
      latencyMs,
      error: err instanceof Error ? err.message : "Failed to connect to analyzer",
    };
  }

  const overallStatus =
    analyzerHealth.status === "healthy" ? "healthy" : "degraded";

  return NextResponse.json({
    status: overallStatus,
    timestamp: new Date().toISOString(),
    services: {
      web: {
        status: "healthy",
        version: "0.1.0",
        uptimeSeconds: Math.floor(process.uptime()),
        environment: process.env.NODE_ENV || "development",
      },
      analyzer: analyzerHealth,
    },
  });
}
