import {
  Compass, House, LogOut, Moon, ReceiptText, Settings, ShoppingBag,
  SlidersHorizontal, Sun, UsersRound,
} from "lucide-react";
import { motion } from "motion/react";
import { Link, NavLink } from "react-router-dom";
import { BrandMark } from "./BrandMark";

const navigation = [
  { to: "/", label: "Home", Icon: House },
  { to: "/settings", label: "Settings", Icon: Settings },
  { to: "/restaurants", label: "Browse", Icon: Compass },
  { to: "/genie", label: "Genie", Icon: () => <BrandMark brand="genie" /> },
  { to: "/groups", label: "Groups", Icon: UsersRound },
  { to: "/preferences", label: "Preferences", Icon: SlidersHorizontal },
  { to: "/cart", label: "Cart", Icon: ShoppingBag },
  { to: "/orders", label: "Orders", Icon: ReceiptText },
];

interface AppHeaderProps {
  signedIn: boolean;
  dark: boolean;
  onThemeToggle: () => void;
  onLogout: () => void;
}

export function AppHeader({ signedIn, dark, onThemeToggle, onLogout }: AppHeaderProps) {
  const ThemeIcon = dark ? Sun : Moon;

  return (
    <header className="app-header">
      <a className="skip-link" href="#main-content" onClick={event => {
        const main = document.getElementById("main-content");
        if (!main) return;
        event.preventDefault();
        main.focus();
      }}>Skip to main content</a>
      <div className="app-header-inner">
        <Link className="brand" to="/" aria-label="Twiggy home">
          <BrandMark />
          <span>Twiggy</span>
        </Link>
        {signedIn && (
          <nav className="app-nav" aria-label="Main navigation">
            {navigation.map(({ to, label, Icon }) => (
              <NavLink className="nav-link" key={to} to={to} end={to === "/"}>
                <Icon aria-hidden="true" size={16} />
                {label}
              </NavLink>
            ))}
          </nav>
        )}
        <div className="header-actions">
          <motion.button
            type="button"
            className="theme-toggle"
            onClick={onThemeToggle}
            aria-label="Toggle dark mode"
            aria-pressed={dark}
            whileTap={{ opacity: 0.75 }}
          >
            <ThemeIcon aria-hidden="true" size={17} />
          </motion.button>
          {signedIn && (
            <button type="button" className="logout-button" onClick={onLogout}>
              <LogOut aria-hidden="true" size={16} /> Log out
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
