"use client";

import React, { useState } from "react";
import { FolderGit2, Play, Loader2, AlertCircle } from "lucide-react";

interface ScanTriggerProps {
  onScan: (targetPath: string) => Promise<void>;
  scanning: boolean;
  error: string | null;
}

export function ScanTrigger({ onScan, scanning, error }: ScanTriggerProps) {
  const [path, setPath] = useState("examples/buggy-python-project");

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (path.trim() && !scanning) {
      onScan(path.trim());
    }
  };

  const presets = [
    { label: "Buggy Python Project", path: "examples/buggy-python-project" },
    { label: "FastAPI Analyzer Engine", path: "services/analyzer/app" },
  ];

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-5 space-y-4">
      <div className="flex items-center justify-between">
        <div className="space-y-1">
          <h3 className="text-sm font-semibold text-white flex items-center gap-2">
            <FolderGit2 className="w-4 h-4 text-indigo-400" />
            Static Codebase Scan
          </h3>
          <p className="text-xs text-slate-400">
            Specify a relative directory or Python file to scan for inadequate logging and swallowed exceptions.
          </p>
        </div>
      </div>

      <form onSubmit={handleSubmit} className="flex flex-col sm:flex-row gap-2.5">
        <input
          type="text"
          value={path}
          onChange={(e) => setPath(e.target.value)}
          placeholder="Path to codebase (e.g. examples/buggy-python-project)..."
          disabled={scanning}
          className="flex-1 px-4 py-2 text-xs font-mono rounded-lg bg-slate-950 border border-slate-800 text-slate-200 placeholder:text-slate-400 focus:outline-none focus:border-indigo-500 disabled:opacity-50 transition"
        />

        <button
          type="submit"
          disabled={scanning || !path.trim()}
          className="px-5 py-2 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white transition flex items-center justify-center gap-2 shadow-sm active:scale-95 disabled:opacity-50 shrink-0"
        >
          {scanning ? (
            <>
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              <span>Scanning AST...</span>
            </>
          ) : (
            <>
              <Play className="w-3.5 h-3.5 fill-current" />
              <span>Run Code Scan</span>
            </>
          )}
        </button>
      </form>

      {/* Preset quick actions */}
      <div className="flex items-center gap-2 text-xs text-slate-400 flex-wrap">
        <span>Presets:</span>
        {presets.map((preset) => (
          <button
            key={preset.path}
            type="button"
            onClick={() => setPath(preset.path)}
            className={`text-[11px] font-mono px-2.5 py-1 rounded-md border transition ${
              path === preset.path
                ? "bg-indigo-950/80 border-indigo-700 text-indigo-300"
                : "bg-slate-950/60 border-slate-800 text-slate-400 hover:text-slate-200 hover:bg-slate-800/60"
            }`}
          >
            {preset.label}
          </button>
        ))}
      </div>

      {/* Error state alert */}
      {error && (
        <div className="rounded-lg bg-rose-950/40 border border-rose-800/80 p-3.5 flex items-start gap-3 text-xs text-rose-300">
          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-rose-400" />
          <div className="space-y-0.5">
            <span className="font-semibold text-rose-200">Scan Error</span>
            <p className="text-rose-300/90 leading-relaxed">{error}</p>
          </div>
        </div>
      )}
    </div>
  );
}
