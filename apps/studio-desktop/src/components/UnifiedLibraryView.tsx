/** Compatibility re-export forwarding to the unified Mod Library page. */
import type { EcosystemId } from '../ecosystems/types';
import { LibraryPage } from '../pages/library/LibraryPage';

export function UnifiedLibraryView({ ecosystem }: { ecosystem: EcosystemId }) {
  return <LibraryPage ecosystem={ecosystem} />;
}
