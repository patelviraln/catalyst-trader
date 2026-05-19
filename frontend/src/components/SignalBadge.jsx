export default function SignalBadge({ label }) {
  const text = label.length > 40 ? label.slice(0, 37) + "…" : label;
  return (
    <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-blue-950 text-blue-300 border border-blue-800">
      {text}
    </span>
  );
}
