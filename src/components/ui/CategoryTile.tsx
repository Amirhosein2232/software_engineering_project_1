import { Contact, GraduationCap, Utensils, Wallet, Wifi } from "lucide-react";
const categories = {
  education: { icon: GraduationCap, label: "آموزش" },
  food: { icon: Utensils, label: "تغذیه" },
  technology: { icon: Wifi, label: "فناوری اطلاعات" },
  students: { icon: Contact, label: "امور دانشجویی" },
  finance: { icon: Wallet, label: "امور مالی" },
};
export function CategoryTile({
  category,
  showLabel = true,
}: {
  category: keyof typeof categories;
  showLabel?: boolean;
}) {
  const { icon: Icon, label } = categories[category];
  return (
    <span className={`ds-category ds-category--${category}`}>
      <span className="ds-category-icon">
        <Icon size={22} aria-hidden="true" />
      </span>
      {showLabel && label}
    </span>
  );
}
