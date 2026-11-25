"use client";

import dynamic from "next/dynamic";
import { Component, type ReactNode } from "react";

// three.js needs the browser (WebGL, window), so the scene is never rendered on the server.
const ThreeScene = dynamic(() => import("@/components/three-scene"), {
  ssr: false,
  loading: () => (
    <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
      Loading 3D view…
    </div>
  ),
});

// If WebGL can't start (or the scene code fails to load), the Canvas throws while rendering.
// Catch it here so only this panel shows a message and the rest of the page keeps working.
class SceneErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (this.state.failed) {
      return (
        <div role="alert" className="flex h-full items-center justify-center p-6 text-center text-sm text-muted-foreground">
          3D view unavailable. Your browser may not support WebGL.
        </div>
      );
    }
    return this.props.children;
  }
}

export function ThreePanel() {
  return (
    <div
      role="group"
      aria-label="3D view of a test scene. Drag to turn, scroll to zoom."
      className="relative min-h-64 flex-1 overflow-hidden rounded-lg border"
    >
      {/* Absolute box: the Canvas needs a parent with a definite size. */}
      <div className="absolute inset-0">
        <SceneErrorBoundary>
          <ThreeScene />
        </SceneErrorBoundary>
      </div>
    </div>
  );
}
