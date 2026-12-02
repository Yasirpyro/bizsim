import { ImageResponse } from "next/og";

export const size = { width: 64, height: 64 };
export const contentType = "image/png";

export default function Icon() {
  return new ImageResponse(
    <div style={{ display: "flex", width: "100%", height: "100%", borderRadius: 13, background: "#152432" }}>
      <div style={{ position: "absolute", left: 17, top: 16, width: 29, height: 15, borderTop: "5px solid #efc496", borderRight: "5px solid #efc496", borderRadius: "0 10px 0 0" }} />
      <div style={{ position: "absolute", left: 17, top: 31, width: 34, height: 17, borderTop: "5px solid #efc496", borderRight: "5px solid #efc496", borderRadius: "0 11px 0 0" }} />
      <div style={{ position: "absolute", left: 17, top: 16, width: 5, height: 33, background: "#efc496" }} />
    </div>,
    size,
  );
}
