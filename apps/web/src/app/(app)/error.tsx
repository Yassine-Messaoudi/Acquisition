"use client";
// Safety net for the app pages: a rendering error shows a message inside the shell instead of a blank page.
import { useEffect } from "react";

export default function AppError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => { console.error(error); }, [error]);
  return (
    <div className="error" role="alert" style={{ marginTop: 24 }}>
      <strong>This page hit an unexpected error.</strong>
      <p style={{ margin: "6px 0 12px" }}>Try again, or reload the page. Check the last change you made before repeating it.</p>
      <div className="row">
        <button className="btn" onClick={reset}>Try again</button>
        <button className="btn" onClick={() => location.reload()}>Reload</button>
      </div>
    </div>
  );
}
