import { NextResponse } from "next/server";

const MAX_PAYLOAD_BYTES = 10 * 1024; // 10 KB limit for scan request JSON
const DEFAULT_TIMEOUT_MS = 15000;

export async function POST(request: Request) {
  try {
    // 1. Enforce payload size boundary
    const contentLength = request.headers.get("content-length");
    if (contentLength && parseInt(contentLength, 10) > MAX_PAYLOAD_BYTES) {
      return NextResponse.json(
        { error: "Payload too large. Scan requests must be under 10KB." },
        { status: 413 }
      );
    }

    let body;
    try {
      body = await request.json();
    } catch {
      return NextResponse.json(
        { error: "Invalid JSON in request body." },
        { status: 400 }
      );
    }

    const targetPath = body?.target_path;

    // 2. Validate target_path
    if (!targetPath || typeof targetPath !== "string" || !targetPath.trim()) {
      return NextResponse.json(
        { error: "Field 'target_path' is required, non-empty, and must be a string." },
        { status: 400 }
      );
    }

    // Sanitize null bytes
    const cleanPath = targetPath.trim().replace(/\0/g, "");

    // 3. Configurable timeout
    const timeoutMs = parseInt(
      process.env.ANALYZER_TIMEOUT_MS || `${DEFAULT_TIMEOUT_MS}`,
      10
    );

    const analyzerUrl =
      process.env.INTERNAL_ANALYZER_URL ||
      process.env.NEXT_PUBLIC_ANALYZER_URL ||
      "http://127.0.0.1:8000";

    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), timeoutMs);

    let response: Response;
    try {
      response = await fetch(`${analyzerUrl}/api/v1/scan`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ target_path: cleanPath }),
        signal: controller.signal,
        cache: "no-store",
      });
    } catch (fetchErr: unknown) {
      if (fetchErr instanceof Error && fetchErr.name === "AbortError") {
        return NextResponse.json(
          {
            error: `Analyzer timed out after ${timeoutMs}ms. For larger codebases, background scan jobs will be enabled in upcoming milestones.`,
          },
          { status: 504 }
        );
      }
      throw fetchErr;
    } finally {
      clearTimeout(timeoutId);
    }

    if (!response.ok) {
      const errorData = await response.json().catch(() => ({}));
      // Sanitize detail messages from FastAPI
      const clientMessage =
        errorData.detail ||
        `Analyzer service error (HTTP ${response.status})`;

      return NextResponse.json(
        { error: clientMessage },
        { status: response.status }
      );
    }

    const report = await response.json();
    return NextResponse.json(report);
  } catch (err: unknown) {
    const message =
      err instanceof Error ? err.message : "Failed to communicate with analyzer service";
    return NextResponse.json(
      {
        error: `FastAPI Analyzer connection failed: ${message}. Make sure the analyzer is running on port 8000.`,
      },
      { status: 502 }
    );
  }
}
