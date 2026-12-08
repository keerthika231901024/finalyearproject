import { useRef, useState } from "react";
import DeleteConfirmDialog from "../components/DeleteConfirmDialog";
import PermissionDialog, { type PermissionRequest } from "../components/PermissionDialog";
import { grantPermission } from "../services/api";
import { ApiError } from "../services/features";
import { setVoiceQuestion, uiLanguage } from "./useVoice";
import { EMERGENCY } from "../components/DeleteConfirmDialog";

type Missing = { capability: string; scope: string };

/** Plain-language explanation of a permission, for people who are not technical. */
export function friendlyPermission(m: Missing): string {
  if (uiLanguage() === "ta") {
    switch (m.capability) {
      case "file_read": return `${m.scope} கோப்புறையில் உள்ள கோப்புகளைப் பார்க்க AION-க்கு அனுமதி தரலாமா?`;
      case "file_access": return `${m.scope} கோப்புறையில் கோப்புகளை உருவாக்க, நகர்த்த அனுமதி தரலாமா?`;
      case "file_delete": return `${m.scope} கோப்புறையிலிருந்து கோப்புகளை மறுசுழற்சித் தொட்டிக்கு அனுப்ப அனுமதி தரலாமா?`;
      case "browser_access": return "இணையத்தைப் பயன்படுத்த (YouTube, இணையதளங்கள், வானிலை, Google) AION-க்கு அனுமதி தரலாமா?";
      case "application_access": return `“${m.scope}” ஆப்பைத் திறக்க AION-க்கு அனுமதி தரலாமா?`;
      case "document_generation": return "உங்களுக்காக ஆவணங்களை எழுத AION-க்கு அனுமதி தரலாமா?";
      case "messaging": return "உங்கள் தொடர்புகளுக்கு வாட்ஸ்அப் மெசேஜ் அனுப்ப AION-க்கு அனுமதி தரலாமா? (ஒவ்வொரு மெசேஜுக்கும் முன் கேட்கும்)";
      default: return `${m.scope} மீது ${m.capability.replace(/_/g, " ")} அனுமதி தேவை.`;
    }
  }
  switch (m.capability) {
    case "file_read": return `Allow AION to look at the files in ${m.scope}?`;
    case "file_access": return `Allow AION to create, move or rename files in ${m.scope}?`;
    case "file_delete": return `Allow AION to move files from ${m.scope} to the Recycle Bin?`;
    case "browser_access": return "Allow AION to use the internet (YouTube, websites, weather, Google)?";
    case "application_access": return `Allow AION to open the app "${m.scope}"?`;
    case "document_generation": return "Allow AION to write documents for you?";
    case "messaging": return "Allow AION to send WhatsApp messages to your saved contacts? (It still asks before every message.)";
    default: return `AION needs ${m.capability.replace(/_/g, " ")} permission on ${m.scope}.`;
  }
}

/**
 * Runs an action that the backend's SecurityGate may refuse, and walks the user
 * through what it needs: a permission dialog for each missing permission
 * (403 with missing_permissions) and an explicit confirmation for HIGH-risk
 * actions (409). Nothing is granted or confirmed without the user's click.
 */
export function useSecureAction() {
  const [permission, setPermission] = useState<PermissionRequest | null>(null);
  const [confirmPath, setConfirmPath] = useState<string | null>(null);
  const resolver = useRef<((ok: boolean) => void) | null>(null);

  // Each question can also be answered by voice ("yes" / "no"), for people who cannot use a mouse.
  const ask = (req: PermissionRequest) => new Promise<boolean>((resolve) => {
    resolver.current = resolve;
    setPermission(req);
    setVoiceQuestion(async (yes) => {
      if (yes) await grantPermission(req.capability, [req.path], false, 30).catch(() => undefined);
      setPermission(null);
      resolve(yes);
    }, req.message);
  });
  const confirm = (path: string) => new Promise<boolean>((resolve) => {
    resolver.current = resolve;
    setConfirmPath(path);
    setVoiceQuestion((yes) => { setConfirmPath(null); resolve(yes); }, path === EMERGENCY
      ? (uiLanguage() === "ta" ? "உங்கள் குடும்பத்திற்கு உதவி செய்தி அனுப்பவா? ஆம் அல்லது இல்லை சொல்லுங்கள்."
        : "Send a help alert to your family now? Say yes or no.")
      : `Please confirm: ${path}.`);
  });

  async function grantAll(missing: Missing[], action: string): Promise<boolean> {
    for (const m of missing) {
      const ok = await ask({
        action, path: m.scope, capability: m.capability,
        message: friendlyPermission(m),
      });
      if (!ok) return false;
    }
    return true;
  }

  async function run<T>(action: string, call: (confirmed: boolean) => Promise<T>, describe = action): Promise<T | null> {
    let confirmed = false;
    for (let attempt = 0; attempt < 6; attempt += 1) {
      try {
        return await call(confirmed);
      } catch (error) {
        if (!(error instanceof ApiError)) throw error;
        const missing: Missing[] = error.detail?.missing_permissions || [];
        if (error.status === 403 && missing.length) {
          if (!(await grantAll(missing, action))) return null;
          continue;
        }
        if (error.status === 409 && !confirmed) {
          if (!(await confirm(describe))) return null;
          confirmed = true;
          continue;
        }
        throw error;
      }
    }
    return null;
  }

  const dialogs = (
    <>
      {permission && (
        <PermissionDialog
          permission={permission}
          currentPermissions={[]}
          onAllow={async (capability, scope, permanent) => {
            setVoiceQuestion(null);
            await grantPermission(capability, [scope], permanent, 30);
            setPermission(null);
            resolver.current?.(true);
          }}
          onCancel={() => {
            setVoiceQuestion(null);
            setPermission(null);
            resolver.current?.(false);
          }}
        />
      )}
      {confirmPath && (
        <DeleteConfirmDialog
          itemPath={confirmPath}
          itemType="file"
          onConfirm={() => {
            setVoiceQuestion(null);
            setConfirmPath(null);
            resolver.current?.(true);
          }}
          onCancel={() => {
            setVoiceQuestion(null);
            setConfirmPath(null);
            resolver.current?.(false);
          }}
        />
      )}
    </>
  );

  return { run, grantAll, confirm, dialogs };
}
