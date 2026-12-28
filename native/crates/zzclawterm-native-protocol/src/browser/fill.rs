//! One explicit login action shared by WebKitGTK, WebView2 and WKWebView.
//! No page-facing API is installed. Only fixed status values leave the host.
use serde::{Deserialize, Serialize};
use zeroize::Zeroizing;

use super::policy::Origin;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum LoginFillOutcome {
    Filled,
    NoForm,
    ForeignOrigin,
    Failed,
}

impl LoginFillOutcome {
    pub fn from_status(status: &str) -> Self {
        match status {
            "filled" => Self::Filled,
            "no_form" => Self::NoForm,
            "foreign" => Self::ForeignOrigin,
            _ => Self::Failed,
        }
    }
}

/// Contains live credentials: deliberately neither Debug nor Clone.
pub struct LoginScript(Zeroizing<Vec<u8>>);

impl LoginScript {
    pub fn prepare(
        origin: &Origin,
        current_url: &str,
        username: &str,
        password: &str,
    ) -> Result<Self, LoginFillOutcome> {
        if !origin.allows(current_url) {
            return Err(LoginFillOutcome::ForeignOrigin);
        }
        if password.is_empty() {
            return Err(LoginFillOutcome::Failed);
        }
        let body = include_bytes!("login.js");
        let mut script = Zeroizing::new(Vec::with_capacity(
            body.len() + 6 * (origin.as_str().len() + username.len() + password.len()) + 16,
        ));
        script.extend_from_slice(body);
        script.push(b'(');
        serde_json::to_writer(&mut *script, &[origin.as_str(), username, password])
            .map_err(|_| LoginFillOutcome::Failed)?;
        script.push(b')');
        Ok(Self(script))
    }

    pub fn source(&self) -> &str {
        std::str::from_utf8(&self.0).expect("bundled script and JSON must be UTF-8")
    }
}

#[cfg(test)]
mod tests {
    use super::{LoginFillOutcome, LoginScript};
    use crate::browser::policy::Origin;
    use crate::browser::{BrowserCommand, BrowserEvent, encode_frame, read_frame};

    #[test]
    fn request_only_identifies_the_click_and_reply_has_a_closed_vocabulary() {
        assert_eq!(
            serde_json::to_value(BrowserCommand::FillLogin { token: 42 }).unwrap(),
            serde_json::json!({"command":"fill_login", "token":42})
        );
        let event = BrowserEvent::LoginFillFinished {
            token: 42,
            outcome: LoginFillOutcome::Filled,
        };
        let frame = encode_frame(&event).unwrap();
        assert_eq!(
            read_frame::<_, BrowserEvent>(&mut frame.as_slice()).unwrap(),
            event
        );
        assert_eq!(
            LoginFillOutcome::from_status("arbitrary text"),
            LoginFillOutcome::Failed
        );
    }

    #[test]
    fn refuses_foreign_or_missing_pages_and_empty_secrets() {
        let origin = Origin::parse("https://console.test/path").unwrap();
        for page in [
            "https://other.test/",
            "http://console.test/",
            "https://console.test:444/",
            "https://user@console.test/",
            "about:blank",
            "",
        ] {
            assert!(matches!(
                LoginScript::prepare(&origin, page, "a", "b"),
                Err(LoginFillOutcome::ForeignOrigin)
            ));
        }
        assert!(matches!(
            LoginScript::prepare(&origin, origin.as_str(), "a", ""),
            Err(LoginFillOutcome::Failed)
        ));
    }

    #[test]
    fn arguments_are_json_data_even_with_quotes_and_control_characters() {
        let origin = Origin::parse("https://console.test:443/path").unwrap();
        let user = "'\"\\\n\0\u{2028}";
        let value = "x%{username}\"); /* </script>";
        let script =
            LoginScript::prepare(&origin, "https://console.test/login", user, value).unwrap();
        let arguments = script
            .source()
            .strip_prefix(include_str!("login.js"))
            .unwrap()
            .strip_prefix('(')
            .unwrap()
            .strip_suffix(')')
            .unwrap();
        assert_eq!(
            serde_json::from_str::<[String; 3]>(arguments).unwrap(),
            ["https://console.test", user, value]
        );
    }
}
