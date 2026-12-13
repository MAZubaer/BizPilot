import { Suspense } from "react";
import BizPilotApp from "@/components/BizPilotApp";

// The app renders in the browser only (session and messages live in localStorage);
// this fallback is the server-rendered HTML until it loads.
export default function Home() {
  return (
    <Suspense
      fallback={
        <div className="flex h-dvh items-center justify-center text-muted" role="status">
          Loading BizPilot…
        </div>
      }
    >
      <BizPilotApp />
    </Suspense>
  );
}
