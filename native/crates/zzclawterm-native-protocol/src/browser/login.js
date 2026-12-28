(function ([origin, username, password]) {
    // A navigation can commit after the native URL check.
    const samePage = () => window.self === window.top && location.origin === origin;
    if (!samePage()) return "foreign";
    const usable = field => {
        if (!field.isConnected || field.readOnly || field.matches(":disabled") ||
            field.closest("[inert], [hidden], [aria-hidden=true]") ||
            !field.getClientRects().length) return false;
        const style = getComputedStyle(field);
        return style.visibility === "visible" && style.opacity !== "0";
    };
    const hint = (field, name) => field.autocomplete.split(/\s+/).includes(name);
    const inputs = Array.from(document.querySelectorAll("input")).filter(usable);
    const passwords = inputs.filter(field => field.type === "password" &&
        !hint(field, "new-password") && !hint(field, "one-time-code"));
    const current = passwords.filter(field => hint(field, "current-password"));
    const candidates = current.length ? current : passwords;
    if (candidates.length !== 1) return "no_form";
    const secret = candidates[0];
    const form = secret.form;
    const safeTarget = () => samePage() && secret.form === form &&
        (!form || new URL(form.action, document.baseURI).origin === origin);
    if (!safeTarget()) return "foreign";
    const names = inputs.slice(0, inputs.indexOf(secret)).filter(field =>
        field.form === form && ["email", "text", "tel"].includes(field.type) &&
        !hint(field, "one-time-code"));
    const explicit = names.filter(field => hint(field, "username"));
    const accounts = explicit.length ? explicit : names;
    if (username && accounts.length > 1) return "no_form";
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
    function write(field, value) {
        setter.call(field, value);
        field.dispatchEvent(new Event("input", {bubbles: true}));
        field.dispatchEvent(new Event("change", {bubbles: true}));
    }
    if (username && accounts.length === 1) write(accounts[0], username);
    // Reactive forms may have replaced inputs or changed their destination.
    if (!usable(secret) || secret.type !== "password" || hint(secret, "new-password") ||
        hint(secret, "one-time-code")) return "no_form";
    if (!safeTarget()) return "foreign";
    write(secret, password);
    return "filled";
})
