import { Icon, addCollection } from "@iconify/react";
import lucideIcons from "@iconify-json/lucide/icons.json";

let registered = false;
if (!registered) {
  addCollection(lucideIcons);
  registered = true;
}

export function AppIcon({ name, size = 16, className = "", ...props }) {
  const iconName = name.includes(":") ? name : `lucide:${name}`;
  return (
    <Icon
      icon={iconName}
      width={size}
      height={size}
      className={className}
      aria-hidden="true"
      {...props}
    />
  );
}
