"use client";

import React from "react";
import { Shield, Sun, ChevronDown, Menu } from "lucide-react";

interface TopBarProps {
  onToggleMobileMenu?: () => void;
  userName?: string;
  userInitials?: string;
}

export function TopBar({
  onToggleMobileMenu,
  userName = "John Doe",
  userInitials = "JD",
}: TopBarProps) {
  return (
    <header className="h-14 bg-[#080D1A] border-b border-[#162238] px-4 lg:px-6 flex items-center justify-between sticky top-0 z-40 w-full select-none">
      {/* Left: Brand + Slogan */}
      <div className="flex items-center gap-3">
        {onToggleMobileMenu && (
          <button
            onClick={onToggleMobileMenu}
            className="p-1 rounded text-[#94a3b8] hover:text-white lg:hidden"
            aria-label="Toggle navigation menu"
          >
            <Menu className="w-5 h-5" />
          </button>
        )}

        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-blue-500/20 to-blue-600/10 border border-blue-500/40 flex items-center justify-center text-blue-400 shadow-sm shadow-blue-500/20">
            <Shield className="w-4 h-4 fill-blue-500/30 text-blue-400" />
          </div>

          <div className="flex items-baseline">
            <span className="text-base font-bold tracking-tight text-white">LogPilot</span>
            <span className="text-base font-bold tracking-tight text-blue-500 ml-1">AI</span>
          </div>
        </div>

        <div className="hidden md:flex items-center pl-6 ml-2 border-l border-[#1a2538] text-xs text-[#94a3b8]">
          Smarter Code Analysis. Safer Applications.
        </div>
      </div>

      {/* Right: Theme Toggle + User Profile */}
      <div className="flex items-center gap-4">
        <button
          className="p-1.5 rounded-lg text-[#94a3b8] hover:text-white hover:bg-[#111c30] transition cursor-pointer"
          title="Toggle color theme"
          aria-label="Toggle color theme"
        >
          <Sun className="w-4 h-4 text-[#94a3b8] hover:text-amber-300 transition" />
        </button>

        <div className="flex items-center gap-2.5 pl-2 cursor-pointer group">
          <div className="w-8 h-8 rounded-full bg-[#1b263b] border border-[#2d3d59] flex items-center justify-center text-[11px] font-semibold text-slate-200 shadow-sm">
            {userInitials}
          </div>
          <span className="text-xs font-medium text-slate-200 group-hover:text-white hidden sm:block">
            {userName}
          </span>
          <ChevronDown className="w-3.5 h-3.5 text-[#64748b] group-hover:text-slate-300 transition" />
        </div>
      </div>
    </header>
  );
}
