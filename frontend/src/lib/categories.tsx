// One colour, icon and name per CCPA category, used on every screen. Colour is never the only
// signal: the icon and name always go with it (UX rules).
import {
  BadgeIndianRupee, Bell, CircleAlert, Clock, EyeOff, HelpCircle, Megaphone, MousePointerClick,
  Repeat, ShoppingCart, type LucideIcon,
} from "lucide-react";

type Category = { name: string; color: string; icon: LucideIcon };

export const CATEGORIES: Record<string, Category> = {
  false_urgency: { name: "False urgency", color: "#d1495b", icon: Clock },
  basket_sneaking: { name: "Basket sneaking", color: "#c76b00", icon: ShoppingCart },
  drip_pricing: { name: "Drip pricing", color: "#a05a00", icon: BadgeIndianRupee },
  subscription_trap: { name: "Subscription trap", color: "#7b2cbf", icon: Repeat },
  confirm_shaming: { name: "Confirm shaming", color: "#b5179e", icon: CircleAlert },
  interface_interference: { name: "Interface interference", color: "#3a0ca3", icon: EyeOff },
  trick_question: { name: "Trick question", color: "#0f6e8c", icon: HelpCircle },
  disguised_ads: { name: "Disguised advertisement", color: "#2b7a3d", icon: Megaphone },
  nagging: { name: "Nagging", color: "#5c677d", icon: Bell },
};

export function category(key: string): Category {
  return CATEGORIES[key] ?? { name: key.replace(/_/g, " "), color: "#5c677d", icon: MousePointerClick };
}

export function CategoryTag({ k }: { k: string }) {
  const c = category(k);
  const Icon = c.icon;
  return (
    <span className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-xs font-medium text-white"
      style={{ background: c.color }}>
      <Icon className="size-3.5" aria-hidden /> {c.name}
    </span>
  );
}
