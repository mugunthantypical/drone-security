export function CameraSwitch({ label, description, checked, onChange }: {
  label: string; description: string; checked: boolean; onChange: () => void;
}) {
  return <button type="button" role="switch" aria-checked={checked} aria-description={description} title={description}
    className="watch-switch"
    onClick={onChange}>
    {label}
    <span className="watch-switch-track" aria-hidden="true"><i/></span>
  </button>;
}
