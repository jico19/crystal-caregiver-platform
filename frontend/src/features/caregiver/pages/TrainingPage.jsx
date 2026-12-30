import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  CheckCircle2,
  GraduationCap,
  Clock,
  Award,
  BookOpen,
  AlertCircle,
  Loader2,
  ClipboardCheck,
} from 'lucide-react';
import { useAuth } from '../../../shared/hooks/useAuth';
import { api } from '../../../shared/services/api';
import { queryClient } from '../../../shared/lib/queryClient';
import useFetch from '../../../shared/hooks/useFetch';
import PageContainer from '../../../shared/components/common/PageContainer';
import PageHeader from '../../../shared/components/common/PageHeader';
import { Card } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import StatusBadge from '../../../shared/components/common/StatusBadge';
import LoadingState from '../../../shared/components/common/LoadingState';

const MODULE_CURRICULUM = [
  {
    match: 'hipaa',
    takeaways: [
      'Share Protected Health Information (PHI) strictly on a minimum-necessary basis.',
      'Never store client identifiers, Medicaid IDs, or care notes on personal devices or social media.',
      'Report any suspected privacy breach or lost paperwork to your supervisor immediately.',
    ],
    questions: [
      {
        q: 'Who may you discuss a client’s health information with?',
        options: [
          'Authorized care team members directly involved in the client’s care',
          'Neighbors asking how the client is doing',
          'Other clients during shift handoff',
        ],
        answer: 0,
      },
      {
        q: 'What should you do if you accidentally lose a printed care plan?',
        options: [
          'Wait until the end of the month to mention it',
          'Notify your agency supervisor/compliance officer immediately',
          'Print another copy and ignore it',
        ],
        answer: 1,
      },
      {
        q: 'Which rule guides how much client PHI should be accessed?',
        options: [
          'Maximum disclosure standard',
          'Minimum necessary standard',
          'Open agency sharing policy',
        ],
        answer: 1,
      },
    ],
  },
  {
    match: 'infection',
    takeaways: [
      'Perform proper hand hygiene for at least 20 seconds before and after every client contact.',
      'Wear disposable gloves when contact with bodily fluids, wounds, or contaminated surfaces is possible.',
      'Dispose of sharps and biohazard items only in designated leak-proof containers.',
    ],
    questions: [
      {
        q: 'How long should you scrub your hands with soap and water?',
        options: ['At least 5 seconds', 'At least 20 seconds', 'Only when visibly soiled'],
        answer: 1,
      },
      {
        q: 'When should gloves be changed during care?',
        options: [
          'Between tasks involving contaminated and clean body sites',
          'Once at the end of the week',
          'Never during a single visit',
        ],
        answer: 0,
      },
      {
        q: 'What is the single most effective step to prevent spreading infection?',
        options: ['Double masking in empty rooms', 'Consistent hand hygiene', 'Opening windows only'],
        answer: 1,
      },
    ],
  },
  {
    match: 'mobility',
    takeaways: [
      'Explain each transfer step to the client before initiating movement.',
      'Lock wheelchair brakes, clear floor hazards, and use a gait belt whenever assisting transfers.',
      'Keep your back straight and lift with your legs, asking for assistance for heavy transfers.',
    ],
    questions: [
      {
        q: 'What must you check before transferring a client into or out of a wheelchair?',
        options: ['Wheelchair brakes are locked', 'TV volume is turned off', 'Client shoes are removed'],
        answer: 0,
      },
      {
        q: 'Which body mechanics practice helps prevent caregiver injury?',
        options: ['Twisting at the waist while lifting', 'Bending at the knees and keeping the load close', 'Pulling clients solely by the wrists'],
        answer: 1,
      },
      {
        q: 'When should you tell the client about the transfer?',
        options: ['Only after moving them', 'Before beginning each step', 'Never, to avoid startling them'],
        answer: 1,
      },
    ],
  },
  {
    match: 'emergency',
    takeaways: [
      'Call 911 immediately for life-threatening symptoms, unresponsiveness, chest pain, or severe falls.',
      'Do not move a client after a serious fall until injury assessment or EMS arrival.',
      'Document every incident objectively and notify the supervising nurse/coordinator promptly.',
    ],
    questions: [
      {
        q: 'What is your first action if a client is unresponsive and not breathing normally?',
        options: ['Call 911 and begin CPR if trained', 'Give the client water', 'Leave to call their neighbor'],
        answer: 0,
      },
      {
        q: 'After a serious fall with possible injury, you should:',
        options: ['Pull the client up immediately', 'Keep the client still and call 911 / follow emergency protocol', 'Leave the room to file paperwork first'],
        answer: 1,
      },
      {
        q: 'How should incident reports be written?',
        options: ['Factual, objective, and timely', 'Based on guesses about what happened', 'Delayed until annual review'],
        answer: 0,
      },
    ],
  },
];

const DEFAULT_CURRICULUM = {
  takeaways: [
    'Respect each client’s dignity, privacy, cultural preferences, and right to participate in care decisions.',
    'Follow the documented Plan of Care strictly and never perform tasks outside your authorized scope.',
    'Communicate changes in client condition, missed visits, or safety hazards to your coordinator promptly.',
  ],
  questions: [
    {
      q: 'What should guide the specific tasks you perform during a visit?',
      options: ['The client’s authorized Plan of Care', 'Personal assumptions', 'Neighbors’ requests'],
      answer: 0,
    },
    {
      q: 'If you notice a sudden change in a client’s condition, you should:',
      options: ['Wait until next month’s review', 'Notify your care coordinator / supervising nurse promptly', 'Ignore it unless asked'],
      answer: 1,
    },
    {
      q: 'Which standard applies to every home-care interaction?',
      options: ['Client dignity, safety, and clear documentation', 'Skipping documentation on short shifts', 'Sharing client details with family friends'],
      answer: 0,
    },
  ],
};

function curriculumForCourse(courseName = '') {
  const lower = String(courseName).toLowerCase();
  return MODULE_CURRICULUM.find((m) => lower.includes(m.match)) || DEFAULT_CURRICULUM;
}

export default function TrainingPage() {
  const { token } = useAuth();
  const [actionLoading, setActionLoading] = useState(null);
  const [errorMsg, setErrorMsg] = useState('');
  const [successMsg, setSuccessMsg] = useState('');

  // Assessment dialog state
  const [activeCourse, setActiveCourse] = useState(null);
  const [answers, setAnswers] = useState({});
  const [attested, setAttested] = useState(false);
  const [quizFeedback, setQuizFeedback] = useState('');

  const { data, isLoading: coursesLoading, error: loadError } = useFetch('/training/courses', { enabled: !!token, defaultData: [] });
  const { data: enrollmentsRes, isLoading: enrollmentsLoading } = useFetch('/training/my-enrollments', { enabled: !!token, defaultData: [] });
  const rawCourses = Array.isArray(data) ? data : data?.courses || [];
  const rawEnrollments = Array.isArray(enrollmentsRes) ? enrollmentsRes : enrollmentsRes?.enrollments || [];
  const enrollmentByCourse = Object.fromEntries(
    rawEnrollments.map((enr) => [String(enr.course_id ?? enr.course), enr])
  );
  const courses = rawCourses.map((c) => {
    const enr = enrollmentByCourse[String(c.id)];
    return {
      ...c,
      enrollment_status: c.enrollment_status || enr?.status || 'not_started',
      completed_at: c.completed_at || enr?.completed_at || null,
    };
  });
  const loading = coursesLoading || enrollmentsLoading;
  const listError = loadError || '';

  async function handleEnroll(courseId) {
    setErrorMsg('');
    setSuccessMsg('');
    setActionLoading(courseId);

    try {
      await api.post(`/training/courses/${courseId}/enroll`, null, token);
      setSuccessMsg('You have enrolled in the training course.');
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['/training/courses'] }),
        queryClient.invalidateQueries({ queryKey: ['/training/my-enrollments'] }),
      ]);
    } catch (err) {
      setErrorMsg(err.detail || 'Enrollment failed.');
    } finally {
      setActionLoading(null);
    }
  }

  function openAssessment(course) {
    setActiveCourse(course);
    setAnswers({});
    setAttested(false);
    setQuizFeedback('');
  }

  async function handleSubmitAssessment() {
    if (!activeCourse) return;
    const curriculum = curriculumForCourse(activeCourse.name);
    const totalQ = curriculum.questions.length;

    if (Object.keys(answers).length < totalQ) {
      setQuizFeedback('Please answer all knowledge check questions before submitting.');
      return;
    }
    const correctCount = curriculum.questions.reduce(
      (sum, q, idx) => sum + (answers[idx] === q.answer ? 1 : 0),
      0
    );
    if (correctCount < 2) {
      setQuizFeedback(`You scored ${correctCount}/${totalQ}. At least 2/${totalQ} is required to pass — please review the takeaways and try again.`);
      return;
    }
    if (!attested) {
      setQuizFeedback('Please confirm the attestation checkbox to complete this module.');
      return;
    }

    const scorePct = Math.round((correctCount / totalQ) * 100);
    setErrorMsg('');
    setSuccessMsg('');
    setActionLoading(activeCourse.id);

    try {
      await api.post(
        `/training/courses/${activeCourse.id}/complete`,
        { quiz_score: scorePct, quiz_passed: true, attested: true },
        token
      );
      setSuccessMsg(`Assessment passed (${scorePct}%)! Certificate issued for "${activeCourse.name}".`);
      setActiveCourse(null);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['/training/courses'] }),
        queryClient.invalidateQueries({ queryKey: ['/training/my-enrollments'] }),
      ]);
    } catch (err) {
      setQuizFeedback(err.detail || 'Failed to complete course.');
    } finally {
      setActionLoading(null);
    }
  }

  if (loading) {
    return (
      <LoadingState
        title="Loading In-Service Training Modules..."
        subtitle="Retrieving mandatory compliance education modules..."
        variant="page"
      />
    );
  }

  const completedCount = courses.filter((c) => c.enrollment_status === 'completed').length;
  const inProgressCount = courses.filter((c) => c.enrollment_status === 'in_progress').length;
  const activeCurriculum = activeCourse ? curriculumForCourse(activeCourse.name) : null;

  return (
    <PageContainer size="wide">
      <PageHeader
        title="Caregiver In-Service Training"
        subtitle="Mandatory compliance education covering client safety, privacy standards, and state healthcare regulations."
      />

      {(errorMsg || listError) && (
        <Alert variant="destructive" className="mb-6">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Error</AlertTitle>
          <AlertDescription>{errorMsg || listError}</AlertDescription>
        </Alert>
      )}

      {successMsg && (
        <Alert className="mb-6 border-emerald-200 bg-emerald-50 text-emerald-900">
          <CheckCircle2 className="h-4 w-4 text-emerald-600" />
          <AlertTitle className="text-emerald-950 font-semibold">Success</AlertTitle>
          <AlertDescription className="text-emerald-800 text-xs">{successMsg}</AlertDescription>
        </Alert>
      )}

      {/* Progress Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-8">
        <Card className="bg-white border-slate-200 shadow-sm p-4">
          <div className="text-xs text-slate-500 font-medium mb-1 flex items-center gap-1.5">
            <BookOpen className="h-3.5 w-3.5 text-slate-400" />
            Total Modules
          </div>
          <div className="text-2xl font-bold text-slate-900">{courses.length}</div>
        </Card>

        <Card className="border-amber-200 bg-amber-50/40 shadow-sm p-4">
          <div className="text-xs text-amber-800 font-medium mb-1 flex items-center gap-1.5">
            <Clock className="h-3.5 w-3.5 text-amber-600" />
            In Progress
          </div>
          <div className="text-2xl font-bold text-amber-900">{inProgressCount}</div>
        </Card>

        <Card className="border-emerald-200 bg-emerald-50/40 shadow-sm p-4">
          <div className="text-xs text-emerald-800 font-medium mb-1 flex items-center gap-1.5">
            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
            Completed
          </div>
          <div className="text-2xl font-bold text-emerald-900">{completedCount}</div>
        </Card>
      </div>

      {/* Courses List */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {courses.map((course) => {
          const status = course.enrollment_status;
          const isBusy = actionLoading === course.id;

          return (
            <Card
              key={course.id}
              className={`p-5 flex flex-col justify-between bg-white border-slate-200 shadow-sm ${
                status === 'completed' ? 'border-emerald-200 bg-emerald-50/10' : ''
              }`}
            >
              <div>
                <div className="flex justify-between items-start gap-2 mb-2">
                  <h2 className="font-semibold text-sm text-slate-900 m-0 flex items-center gap-1.5">
                    <GraduationCap className="h-4 w-4 text-emerald-600 shrink-0" />
                    {course.name}
                  </h2>
                  <StatusBadge
                    status={status}
                    label={status.replace('_', ' ')}
                    size="xs"
                  />
                </div>

                <div className="text-xs text-emerald-700 font-medium mb-2 flex items-center gap-1">
                  <Clock size={12} className="text-emerald-600" />
                  Duration: {course.duration_hours} hour{course.duration_hours > 1 ? 's' : ''}
                </div>

                <p className="text-slate-600 text-xs leading-normal mb-4">
                  {course.description || 'Required annual continuing education module with knowledge check.'}
                </p>
              </div>

              <div>
                {status === 'not_started' && (
                  <Button
                    type="button"
                    disabled={isBusy}
                    onClick={() => handleEnroll(course.id)}
                    className="bg-emerald-600 hover:bg-emerald-700 text-white w-full h-8 text-xs gap-1.5"
                  >
                    {isBusy ? (
                      <>
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        Enrolling...
                      </>
                    ) : (
                      'Enroll Module'
                    )}
                  </Button>
                )}

                {status === 'in_progress' && (
                  <Button
                    type="button"
                    disabled={isBusy}
                    onClick={() => openAssessment(course)}
                    className="bg-emerald-600 hover:bg-emerald-700 text-white w-full h-8 text-xs gap-1.5"
                  >
                    <ClipboardCheck className="h-3.5 w-3.5" />
                    Start Assessment &amp; Complete
                  </Button>
                )}

                {status === 'completed' && (
                  <div className="space-y-2">
                    <div className="text-center font-medium text-xs text-emerald-700 bg-emerald-50 py-1.5 px-2 rounded-md border border-emerald-200 inline-flex items-center justify-center gap-1 w-full">
                      <CheckCircle2 size={13} /> Completed on {course.completed_at ? new Date(course.completed_at).toLocaleDateString() : 'Record'}
                    </div>
                    <Button
                      variant="outline"
                      size="sm"
                      asChild
                      className="w-full h-8 text-xs border-slate-200 text-slate-700 hover:bg-slate-50 gap-1.5"
                    >
                      <Link to={`/caregiver/training-certificate/${course.id}`}>
                        <Award size={13} className="text-emerald-600" />
                        View Certificate
                      </Link>
                    </Button>
                  </div>
                )}
              </div>
            </Card>
          );
        })}
      </div>

      {/* Knowledge Check & Attestation Dialog */}
      <Dialog open={Boolean(activeCourse)} onOpenChange={(open) => { if (!open) setActiveCourse(null); }}>
        <DialogContent className="max-w-xl max-h-[85vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle className="text-base font-bold text-slate-900">
              {activeCourse?.name}
            </DialogTitle>
            <DialogDescription className="text-xs text-slate-500">
              Review the key clinical takeaways, pass the knowledge check (at least 2 of 3 correct), and confirm your attestation.
            </DialogDescription>
          </DialogHeader>

          {activeCurriculum && (
            <div className="space-y-4 py-2">
              <div className="rounded-lg bg-slate-50 border border-slate-200 p-3">
                <h3 className="text-xs font-semibold text-slate-800 uppercase tracking-wide mb-2 m-0">
                  Key Takeaways
                </h3>
                <ul className="list-disc list-inside space-y-1 text-xs text-slate-600 m-0">
                  {activeCurriculum.takeaways.map((point, idx) => (
                    <li key={idx}>{point}</li>
                  ))}
                </ul>
              </div>

              <div className="space-y-3">
                {activeCurriculum.questions.map((item, qIdx) => (
                  <div key={qIdx} className="rounded-lg border border-slate-200 p-3 space-y-2">
                    <p className="text-xs font-semibold text-slate-900 m-0">
                      {qIdx + 1}. {item.q}
                    </p>
                    <div className="space-y-1.5">
                      {item.options.map((opt, optIdx) => (
                        <label
                          key={optIdx}
                          className="flex items-start gap-2 text-xs text-slate-700 cursor-pointer"
                        >
                          <input
                            type="radio"
                            name={`q-${qIdx}`}
                            checked={answers[qIdx] === optIdx}
                            onChange={() => setAnswers((prev) => ({ ...prev, [qIdx]: optIdx }))}
                            className="mt-0.5 accent-emerald-600"
                          />
                          <span>{opt}</span>
                        </label>
                      ))}
                    </div>
                  </div>
                ))}
              </div>

              <label className="flex items-start gap-2 rounded-lg bg-emerald-50/60 border border-emerald-200 p-3 text-xs text-slate-800 cursor-pointer">
                <input
                  type="checkbox"
                  checked={attested}
                  onChange={(e) => setAttested(e.target.checked)}
                  className="mt-0.5 accent-emerald-600"
                />
                <span>
                  I attest that I have reviewed the training material and completed this assessment myself.
                </span>
              </label>

              {quizFeedback && (
                <Alert variant="destructive">
                  <AlertCircle className="h-4 w-4" />
                  <AlertDescription className="text-xs">{quizFeedback}</AlertDescription>
                </Alert>
              )}
            </div>
          )}

          <DialogFooter className="gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setActiveCourse(null)}
              className="h-8 text-xs"
            >
              Cancel
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={actionLoading === activeCourse?.id}
              onClick={handleSubmitAssessment}
              className="bg-emerald-600 hover:bg-emerald-700 text-white h-8 text-xs gap-1.5"
            >
              {actionLoading === activeCourse?.id ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Submitting...
                </>
              ) : (
                'Submit & Complete Module'
              )}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </PageContainer>
  );
}
