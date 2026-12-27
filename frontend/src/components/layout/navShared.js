import {
  HomeIcon, UserGroupIcon, AcademicCapIcon, CalendarIcon,
  VideoCameraIcon, ClipboardDocumentListIcon, ShieldCheckIcon,
  CpuChipIcon, ExclamationTriangleIcon, ArrowPathIcon,
  DocumentMagnifyingGlassIcon, ServerIcon, CheckCircleIcon,
  BuildingOfficeIcon, Cog6ToothIcon, ChartBarIcon, LinkIcon,
} from '@heroicons/react/24/outline';
import { WORKSPACE_TAB_GUARDS } from '../../utils/roleRoutes';

// Icon name (from the route registry) → component. Shared by the desktop
// Sidebar and the mobile BottomTabBar so both stay in sync.
export const NAV_ICONS = {
  home: HomeIcon,
  users: UserGroupIcon,
  academic: AcademicCapIcon,
  calendar: CalendarIcon,
  camera: VideoCameraIcon,
  clipboard: ClipboardDocumentListIcon,
  shield: ShieldCheckIcon,
  cpu: CpuChipIcon,
  warning: ExclamationTriangleIcon,
  sync: ArrowPathIcon,
  doc: DocumentMagnifyingGlassIcon,
  server: ServerIcon,
  check: CheckCircleIcon,
  building: BuildingOfficeIcon,
  cog: Cog6ToothIcon,
  chart: ChartBarIcon,
  link: LinkIcon,
};

// A workspace entry is "active" for its own path and for any of its
// tab deep-links (/app/sessions/verification etc.).
const TAB_PATHS = Object.keys(WORKSPACE_TAB_GUARDS);

export function matchesTabChild(pathname, to) {
  if (to === '/academics' && (pathname === '/academics' || pathname.startsWith('/academics/') || pathname.startsWith('/app/academic'))) {
    return true;
  }
  if (to === '/app/devices' && (pathname === '/devices' || pathname.startsWith('/devices/'))) {
    return true;
  }
  if (to === '/app/compliance' && (pathname === '/compliance' || pathname.startsWith('/compliance/'))) {
    return true;
  }
  return TAB_PATHS.some(base => base === to && pathname.startsWith(`${base}/`));
}
