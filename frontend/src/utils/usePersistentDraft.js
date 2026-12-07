import { useEffect, useState } from "react";
import { readDraft, writeDraft } from "./draftStorage";

export default function usePersistentDraft(key, fallback) {
  const [value, setValue] = useState(() => readDraft(key, fallback));
  useEffect(() => { writeDraft(key, value); }, [key, value]);
  return [value, setValue];
}
