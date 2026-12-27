import { useState, type FormEventHandler } from "react";
import { ArrowRight, CircleAlert, Eye, EyeOff, LoaderCircle, LockKeyhole, Mail, UserRound } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import "../styles/auth.css";

interface AuthScreenProps {
  signup: boolean;
  email: string;
  password: string;
  name: string;
  error: string;
  submitting: boolean;
  onEmailChange: (value: string) => void;
  onPasswordChange: (value: string) => void;
  onNameChange: (value: string) => void;
  onSwitch: () => void;
  onSubmit: FormEventHandler<HTMLFormElement>;
}

export function AuthScreen({
  signup, email, password, name, error, submitting,
  onEmailChange, onPasswordChange, onNameChange, onSwitch, onSubmit,
}: AuthScreenProps) {
  const [showPassword, setShowPassword] = useState(false);
  const reduceMotion = useReducedMotion();
  const heading = signup ? "Create account" : "Sign in";

  return (
    <section className="auth-layout" aria-labelledby="auth-title">
      <div className="auth-art">
        <div className="auth-art-photo" aria-hidden="true" />
        <div className="auth-art-copy">
          <p>Good food.<br />Made personal.</p>
          <span>Discover dishes that fit your taste, preferences, and budget.</span>
        </div>
      </div>

      <form className="auth-form" onSubmit={onSubmit} aria-busy={submitting}>
        <motion.div
          key={heading}
          initial={reduceMotion ? false : { opacity: 0, y: 5 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.2 }}
          className="auth-heading"
        >
          <h1 id="auth-title">{heading}</h1>
          <p>{signup ? "Set up your account to find your next favourite meal." : "Welcome back. Let’s find your next meal."}</p>
        </motion.div>

        {signup && (
          <motion.div
            initial={reduceMotion ? false : { opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.2 }}
          >
            <label htmlFor="auth-name">Name</label>
            <div className="auth-field">
              <UserRound aria-hidden="true" size={18} />
              <input id="auth-name" autoComplete="name" required value={name} onChange={event => onNameChange(event.target.value)} />
            </div>
          </motion.div>
        )}

        <div>
          <label htmlFor="auth-email">Email</label>
          <div className="auth-field">
            <Mail aria-hidden="true" size={18} />
            <input id="auth-email" type="email" autoComplete="email" required value={email} onChange={event => onEmailChange(event.target.value)} />
          </div>
        </div>
        <div>
          <label htmlFor="auth-password">Password</label>
          <div className="auth-field auth-password">
            <LockKeyhole aria-hidden="true" size={18} />
            <input
              id="auth-password"
              type={showPassword ? "text" : "password"}
              autoComplete={signup ? "new-password" : "current-password"}
              required
              minLength={signup ? 10 : 1}
              aria-describedby={signup ? "auth-password-hint" : undefined}
              value={password}
              onChange={event => onPasswordChange(event.target.value)}
            />
            <button
              type="button"
              className="auth-visibility"
              aria-label={showPassword ? "Hide password" : "Show password"}
              onClick={() => setShowPassword(value => !value)}
            >
              {showPassword ? <EyeOff aria-hidden="true" size={19} /> : <Eye aria-hidden="true" size={19} />}
            </button>
          </div>
          {signup && <small id="auth-password-hint">Use at least 10 characters.</small>}
        </div>

        {error && <p className="auth-error" role="alert"><CircleAlert aria-hidden="true" size={18} />{error}</p>}
        <button className="primary auth-submit" type="submit" disabled={submitting}>
          {submitting ? <LoaderCircle className="auth-spinner" aria-hidden="true" size={18} /> : <ArrowRight aria-hidden="true" size={18} />}
          {submitting ? (signup ? "Creating account…" : "Signing in…") : heading}
        </button>
        {submitting && <span className="sr-only" role="status">{signup ? "Creating account" : "Signing in"}</span>}
        <div className="auth-switch">
          <span>{signup ? "Already have an account?" : "New to Twiggy Genie?"}</span>
          <button type="button" disabled={submitting} onClick={() => { setShowPassword(false); onSwitch(); }}>
            {signup ? "Sign in" : "Create an account"}
          </button>
        </div>
      </form>
    </section>
  );
}
