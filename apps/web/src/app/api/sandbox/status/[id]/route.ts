import { NextResponse } from "next/server";

const DEFAULT_TIMEOUT_MS = 10000;

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ id: string }> }
) {
  try {
    const { id: validationId } = await params;

    if (!validationId || typeof validationId !== "string") {
      return NextResponse.json(
        { error: "Missing or invalid validation ID." },
        { status: 400 }
      );
    }

    // Sanitize: only allow alphanumeric and hyphens
    if (!/^[a-zA-Z0-9-]{1,64}$/.test(validationId)) {
      return NextResponse.json(
        { error: "Invalid validation ID format." },
        { status: 400 }
      );
    }

    const analyzerUrl =
      process.env.INTERNAL_ANALYZER_URL ||
      process.env.NEXT_PUBLIC_ANALYZER_URL ||
      "http://127.0.0.1:8000";

    const timeoutMs = parseInt(
      process.env.ANALYZER_TIMEOUT_MS || `${DEFAULT_TIMEOUT_MS}`,
      10
    );

    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), timeoutMs);

    let response: Response;
    try {
      response = await fetch(
        `${analyzerUrl}/api/v1/sandbox/status/${encodeURIComponent(validationId)}`,
        {
          method: "GET",
          headers: { "Content-Type": "application/json" },
          signal: controller.signal,
          cache: "no-store",
        }
      );
    } catch (fetchErr: unknown) {
      if (fetchErr instanceof Error && fetchErr.name === "AbortError") {
        return NextResponse.json(
          { error: `Status request timed out after ${timeoutMs}ms.` },
          { status: 504 }
        );
      }
      return NextResponse.json(
        { error: "Unable to reach analyzer service for validation status." },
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
            `Sandbox status service returned status ${response.status}`,
        },
        { status: response.status }
      );
    }

    return NextResponse.json(data);
  } catch (err: unknown) {
    const message =
      err instanceof Error
        ? err.message
        : "Internal server error during validation status lookup.";
    return NextResponse.json({ error: message }, { status: 500 });
  }
}
