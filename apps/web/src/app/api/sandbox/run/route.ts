import { NextResponse } from "next/server";

const MAX_PAYLOAD_BYTES = 10 * 1024; // 10 KB limit
const DEFAULT_TIMEOUT_MS = 25000;

export async function POST(request: Request) {
  try {
    const contentLength = request.headers.get("content-length");
    if (contentLength && parseInt(contentLength, 10) > MAX_PAYLOAD_BYTES) {
      return NextResponse.json(
        { error: "Payload too large. Sandbox requests must be under 10KB." },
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

    if (!body?.patch_id) {
      return NextResponse.json(
        { error: "Missing required field: 'patch_id'." },
        { status: 400 }
      );
    }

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
      response = await fetch(`${analyzerUrl}/api/v1/sandbox/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal: controller.signal,
        cache: "no-store",
      });
    } catch (fetchErr: unknown) {
      if (fetchErr instanceof Error && fetchErr.name === "AbortError") {
        return NextResponse.json(
          { error: `Isolated test run timed out after ${timeoutMs}ms.` },
          { status: 504 }
        );
      }
      return NextResponse.json(
        { error: "Unable to reach analyzer service for sandbox execution." },
        { status: 502 }
      );
    } finally {
      clearTimeout(timeoutId);
    }

    const data = await response.json().catch(() => null);

    if (!response.ok) {
      return NextResponse.json(
        {
          error:
            data?.detail ||
            data?.error ||
            `Sandbox execution service returned status ${response.status}`,
        },
        { status: response.status }
      );
    }

    return NextResponse.json(data);
  } catch (err: unknown) {
    const message =
      err instanceof Error ? err.message : "Internal server error during sandbox execution.";
    return NextResponse.json({ error: message }, { status: 500 });
  }
}
