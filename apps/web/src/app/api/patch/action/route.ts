import { NextResponse } from "next/server";

const MAX_PAYLOAD_BYTES = 10 * 1024; // 10 KB limit
const DEFAULT_TIMEOUT_MS = 15000;

export async function POST(request: Request) {
  try {
    const contentLength = request.headers.get("content-length");
    if (contentLength && parseInt(contentLength, 10) > MAX_PAYLOAD_BYTES) {
      return NextResponse.json(
        { error: "Payload too large. Action requests must be under 10KB." },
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

    if (!body?.patch_id || !body?.action) {
      return NextResponse.json(
        { error: "Missing required fields: 'patch_id' and 'action' ('approve', 'reject', 'validate')." },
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
      response = await fetch(`${analyzerUrl}/api/v1/patch/action`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal: controller.signal,
        cache: "no-store",
      });
    } catch (fetchErr: unknown) {
      if (fetchErr instanceof Error && fetchErr.name === "AbortError") {
        return NextResponse.json(
          { error: `Patch action timed out after ${timeoutMs}ms.` },
          { status: 504 }
        );
      }
      throw fetchErr;
    } finally {
      clearTimeout(timeoutId);
    }

    if (!response.ok) {
      const errorData = await response.json().catch(() => ({}));
      const clientMessage =
        errorData.detail || `Patch action error (HTTP ${response.status})`;

      return NextResponse.json(
        { error: clientMessage },
        { status: response.status }
      );
    }

    const updatedPatch = await response.json();
    return NextResponse.json(updatedPatch);
  } catch (err: unknown) {
    const message =
      err instanceof Error ? err.message : "Failed to communicate with patch service";
    return NextResponse.json(
      { error: `Patch action connection failed: ${message}` },
      { status: 503 }
    );
  }
}
