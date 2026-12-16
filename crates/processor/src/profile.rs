//! Optional, manual export only. Never read or modify the running Krita profile.
use anyhow::{Context, Result, anyhow, ensure};
use argon2::{Algorithm, Argon2, Params, Version};
use chacha20poly1305::{
    KeyInit, XChaCha20Poly1305, XNonce,
    aead::{Aead, Payload},
};
use std::{
    fs,
    io::{self, IsTerminal, Write},
    path::Path,
};
use zeroize::Zeroizing;

const PROFILE: &[u8] = include_bytes!("../assets/profile.vault");
// Versioned identifier, 16-byte salt and 24-byte XChaCha nonce.
const MAGIC: &[u8; 8] = b"KRITARC1";
const HEADER: usize = MAGIC.len() + 16 + 24;

fn cipher(password: &str, salt: &[u8]) -> Result<XChaCha20Poly1305> {
    ensure!(!password.trim().is_empty(), "password required");
    let mut key = Zeroizing::new([0u8; 32]);
    let params = Params::new(65_536, 3, 1, Some(32)).map_err(|e| anyhow!("{e}"))?;
    Argon2::new(Algorithm::Argon2id, Version::V0x13, params)
        .hash_password_into(password.as_bytes(), salt, &mut *key)
        .map_err(|e| anyhow!("{e}"))?;
    Ok(XChaCha20Poly1305::new((&*key).into()))
}

fn unlock(bytes: &[u8], password: &str) -> Result<Zeroizing<Vec<u8>>> {
    ensure!(
        bytes.starts_with(MAGIC) && bytes.len() > HEADER + 16,
        "invalid profile"
    );
    let (header, msg) = bytes.split_at(HEADER);
    let nonce = XNonce::try_from(&header[24..]).expect("fixed header");
    cipher(password, &header[8..24])?
        .decrypt(&nonce, Payload { msg, aad: header })
        .map(Zeroizing::new)
        .map_err(|_| anyhow!("wrong password or damaged profile"))
}

fn save(path: &Path, bytes: &[u8]) -> Result<()> {
    let dir = path.parent().context("missing export directory")?;
    fs::create_dir_all(dir)?;
    let mut file = tempfile::NamedTempFile::new_in(dir)?;
    file.write_all(bytes)?;
    file.as_file().sync_all()?;
    file.persist_noclobber(path)
        .context("cannot export without overwriting an existing file")?;
    Ok(())
}

pub fn export() -> Result<()> {
    let path = Path::new("target/profile/kritarc");
    ensure!(
        !path.try_exists()?,
        "move {} before exporting again",
        path.display()
    );
    let term = console::Term::stderr();
    ensure!(
        io::stdin().is_terminal() && term.is_term(),
        "interactive terminal required"
    );
    term.write_str("Profile password (docs/PROFILE.md): ")?;
    let password = Zeroizing::new(term.read_secure_line()?);
    let profile = unlock(PROFILE, &password)?;
    save(path, &profile)?;
    println!(
        "Exported {}. Review before merging. Krita settings unchanged.",
        path.display()
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn authenticate_before_export() {
        assert!(PROFILE.starts_with(MAGIC));
        assert!(unlock(PROFILE, "").is_err());
        assert!(unlock(&PROFILE[..HEADER], "test").is_err());
        let mut sample = MAGIC.to_vec();
        sample.resize(HEADER, 1);
        let key = cipher("fixture", &sample[8..24]).unwrap();
        let msg = b"synthetic preferences";
        let sealed = key
            .encrypt(&XNonce::from([1; 24]), Payload { msg, aad: &sample })
            .unwrap();
        sample.extend(sealed);
        assert_eq!(unlock(&sample, "fixture").unwrap().as_slice(), msg);
        assert!(unlock(&sample, "wrong").is_err());
        sample[HEADER] ^= 1;
        assert!(unlock(&sample, "fixture").is_err());
    }

    #[test]
    fn never_overwrite_an_export() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("kritarc");
        save(&path, b"existing").unwrap();
        assert!(save(&path, b"replacement").is_err());
        assert_eq!(fs::read(path).unwrap(), b"existing");
        assert_eq!(fs::read_dir(dir.path()).unwrap().count(), 1);
    }
}
