/**
 * Landing page content model.
 *
 * Copy is grounded in what FaceTrack actually does (see README / backend):
 *  - InsightFace buffalo_l 512-D templates, encrypted at rest (Fernet)
 *  - configurable attendance policies (grace, late, early departure, etc.)
 *  - REST adapter + CSV/ZIP import + sync with an existing School Management System
 *  - consent records, deletion receipts, retention automation, RBAC, tenancy
 *  - session recognition with pending-verification for uncertain matches
 */
import {
  FingerPrintIcon, AdjustmentsHorizontalIcon, ArrowsRightLeftIcon,
  VideoCameraIcon, ChartBarIcon, ShieldCheckIcon,
  ClockIcon, LockClosedIcon, CircleStackIcon, DocumentTextIcon,
  ExclamationTriangleIcon, UserGroupIcon,
} from '@heroicons/react/24/outline';

export const NAV_LINKS = [
  { id: 'home', label: 'Home' },
  { id: 'features', label: 'Features' },
  { id: 'how-it-works', label: 'How It Works' },
  { id: 'integrations', label: 'Integrations' },
  { id: 'security', label: 'Security' },
  { id: 'about', label: 'About' },
];

export const FEATURES = [
  {
    icon: FingerPrintIcon,
    title: 'Automated Facial Recognition',
    description:
      'Students are recognised from classroom camera frames using encrypted face templates, '
      + 'so attendance is captured without roll calls or sign-in sheets.',
  },
  {
    icon: AdjustmentsHorizontalIcon,
    title: 'Configurable Attendance Policies',
    description:
      'Set grace periods, late thresholds, early-departure rules and minimum presence ratios '
      + 'per institution or per course — the rules are enforced consistently.',
  },
  {
    icon: ArrowsRightLeftIcon,
    title: 'Seamless SMS Integration',
    description:
      'Sync students, courses and timetables from your existing School Management System and '
      + 'push approved attendance results back — no system replacement required.',
  },
  {
    icon: VideoCameraIcon,
    title: 'Real-Time Classroom Monitoring',
    description:
      'Follow live sessions as frames arrive, see recognition confidence at a glance, and '
      + 'route uncertain matches to a lecturer verification queue.',
  },
  {
    icon: ChartBarIcon,
    title: 'Intelligent Attendance Analytics',
    description:
      'Track attendance trends, course-level performance and eligibility warnings from a '
      + 'single dashboard built for administrators and lecturers.',
  },
  {
    icon: ShieldCheckIcon,
    title: 'Secure Biometric Management',
    description:
      'Templates are encrypted at rest and never returned by the API. Consent, deletion '
      + 'receipts and retention periods are managed per institution.',
  },
];

export const WORKFLOW = [
  {
    step: '01',
    title: 'Connect your School Management System',
    description: 'Add a connection using the REST adapter or import records from CSV files.',
  },
  {
    step: '02',
    title: 'Synchronise academic records',
    description: 'Students, courses and timetables are pulled into FaceTrack and kept in step.',
  },
  {
    step: '03',
    title: 'Enroll student biometrics',
    description: 'Students self-enroll from their portal, or staff run a bulk CSV + photo upload.',
  },
  {
    step: '04',
    title: 'Register classrooms and cameras',
    description: 'Attach camera sources to rooms so sessions know where to look.',
  },
  {
    step: '05',
    title: 'Configure attendance policies',
    description: 'Define grace periods, late and early-departure rules, and eligibility thresholds.',
  },
  {
    step: '06',
    title: 'Start classroom sessions',
    description: 'Lecturers open a session manually or let the timetable open it automatically.',
  },
  {
    step: '07',
    title: 'Process facial recognition',
    description: 'Frames are matched against enrolled templates and attendance observations recorded.',
  },
  {
    step: '08',
    title: 'Synchronise attendance results',
    description: 'Finalised attendance is pushed back to your School Management System.',
  },
];

export const TECH_STEPS = [
  {
    icon: VideoCameraIcon,
    title: 'Capture',
    description: 'A classroom camera captures frames throughout the session.',
  },
  {
    icon: FingerPrintIcon,
    title: 'Detect',
    description: 'Face detection identifies the faces visible in each frame.',
  },
  {
    icon: CircleStackIcon,
    title: 'Recognise',
    description: 'Detected faces are compared with enrolled encrypted templates.',
  },
  {
    icon: ClockIcon,
    title: 'Observe',
    description: 'Recognition results are recorded as time-stamped attendance observations.',
  },
  {
    icon: AdjustmentsHorizontalIcon,
    title: 'Calculate',
    description: 'Attendance policies turn observations into present, late or absent outcomes.',
  },
  {
    icon: ExclamationTriangleIcon,
    title: 'Verify',
    description: 'Uncertain matches are sent to a lecturer for manual verification.',
  },
];

export const INTEGRATION_CHANNELS = [
  {
    icon: ArrowsRightLeftIcon,
    title: 'REST API',
    description:
      'Connect your School Management System through a REST adapter to synchronise students, '
      + 'courses, timetables and attendance results.',
  },
  {
    icon: DocumentTextIcon,
    title: 'CSV / Excel / JSON import & export',
    description:
      'Import student rosters and export attendance data in common file formats when a live '
      + 'connection is not available.',
  },
  {
    icon: UserGroupIcon,
    title: 'Custom integration adapters',
    description:
      'The adapter layer is pluggable, so institutions with bespoke systems can add a '
      + 'connector without changing the rest of the platform.',
  },
];

export const POLICY_SETTINGS = [
  { key: 'Grace period', value: '5 min', hint: 'Arrivals within the window are still present' },
  { key: 'Late threshold', value: '15 min', hint: 'Arrivals after this are marked late' },
  { key: 'Early departure', value: '10 min', hint: 'Leaving this early flags the session' },
  { key: 'Minimum presence', value: '75%', hint: 'Share of session time required to count' },
  { key: 'Eligibility', value: '70%', hint: 'Cumulative attendance required for exams' },
];

export const SECURITY_ITEMS = [
  {
    icon: LockClosedIcon,
    title: 'Protected biometric templates',
    description: 'Face templates are encrypted at rest and are never returned by the API.',
  },
  {
    icon: UserGroupIcon,
    title: 'Role-based access control',
    description: 'Seven distinct roles limit what each user can see and do.',
  },
  {
    icon: CircleStackIcon,
    title: 'Institution-level data isolation',
    description: 'Data is scoped to the institution that owns it; tenants cannot see each other.',
  },
  {
    icon: DocumentTextIcon,
    title: 'Consent management',
    description: 'Consent is recorded against a versioned policy before any template is created.',
  },
  {
    icon: ClockIcon,
    title: 'Audit trails',
    description: 'Administrative actions and data changes are written to an audit log.',
  },
  {
    icon: ShieldCheckIcon,
    title: 'Data retention controls',
    description: 'Per-institution retention windows purge temporary media and inactive records.',
  },
  {
    icon: ExclamationTriangleIcon,
    title: 'Manual verification alternatives',
    description: 'Uncertain matches can be reviewed and confirmed by a lecturer.',
  },
];
