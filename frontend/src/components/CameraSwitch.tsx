export function CameraSwitch({ label, description, checked, onChange }: {
  label: string; description: string; checked: boolean; onChange: () => void;
}) {
  return <button type="button" role="switch" aria-checked={checked} aria-description={description} title={description}
    className="flex min-h-8 items-center gap-2 rounded px-1.5 text-xs text-slate-300 hover:text-white focus-visible:outline-sky-400"
    onClick={onChange}>
    {label}
    <span aria-hidden="true" className={`relative inline-flex h-4 w-7 shrink-0 items-center rounded-full ${checked ? "bg-sky-600" : "bg-slate-600"}`}>
      <span className={`size-3 rounded-full bg-white transition-transform motion-reduce:transition-none ${checked ? "translate-x-3.5" : "translate-x-0.5"}`}/>
    </span>
  </button>;
}
