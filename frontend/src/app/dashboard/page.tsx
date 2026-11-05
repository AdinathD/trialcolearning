'use client';

import React, { useState, useEffect, useRef } from 'react';
import { useRouter } from 'next/navigation';
import { useAuthStore } from '../../store/authStore';
import api from '../../services/api';
import { normalizeTopicMasteryEntries } from '../../lib/utils';
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts';

export default function DashboardPage() {
  const router = useRouter();
  const { user, isAuthenticated, logout } = useAuthStore();

  const [exams, setExams] = useState<any[]>([]);
  const [studentAnalytics, setStudentAnalytics] = useState<any>(null);
  const [teacherAnalytics, setTeacherAnalytics] = useState<any>(null);
  const [assignments, setAssignments] = useState<any[]>([]);
  const [assignmentSubmissions, setAssignmentSubmissions] = useState<any[]>([]);
  const [facultyAssignmentSubmissions, setFacultyAssignmentSubmissions] = useState<any[]>([]);
  const [selectedAssignment, setSelectedAssignment] = useState<any>(null);
  const [expandedAssignmentSubmissions, setExpandedAssignmentSubmissions] = useState<Set<number>>(new Set());
  const [assignmentAnswer, setAssignmentAnswer] = useState('');
  const [assignmentSubmitting, setAssignmentSubmitting] = useState(false);
  const [assignmentCreating, setAssignmentCreating] = useState(false);
  const [rerunningAssignmentSubmissionId, setRerunningAssignmentSubmissionId] = useState<number | null>(null);
  const [assignmentTitle, setAssignmentTitle] = useState('');
  const [assignmentInstructions, setAssignmentInstructions] = useState('');
  const [assignmentReferenceAnswer, setAssignmentReferenceAnswer] = useState('');
  const [assignmentSubject, setAssignmentSubject] = useState('Data Structures');
  const [assignmentTopic, setAssignmentTopic] = useState('Core Concepts');
  const [assignmentMarks, setAssignmentMarks] = useState(100);
  const [assignmentDueDate, setAssignmentDueDate] = useState('');

  // Forms
  const [subject, setSubject] = useState('Data Structures');
  const [topic, setTopic] = useState('Trees');
  const [difficulty, setDifficulty] = useState('Medium');
  const [numQuestions, setNumQuestions] = useState(5);
  const [duration, setDuration] = useState(30);
  const [dueDate, setDueDate] = useState<string>('');
  const [questionTypes, setQuestionTypes] = useState<string[]>(['MCQ']);
  const [generating, setGenerating] = useState(false);

  // RAG upload
  const [uploadedFiles, setUploadedFiles] = useState<any[]>([]);
  const [selectedFileId, setSelectedFileId] = useState<string>('');
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [ragGenerating, setRagGenerating] = useState(false);

  // Student Phase: Submission Upload modal / state
  const [submittingAttemptId, setSubmittingAttemptId] = useState<number | null>(null);
  const [submissionDoc, setSubmissionDoc] = useState<File | null>(null);
  const [submissionNotes, setSubmissionNotes] = useState<string>('');
  const [uploadingSubmission, setUploadingSubmission] = useState(false);

  // Faculty Phase: Evaluating submission status
  const [evaluatingAttemptId, setEvaluatingAttemptId] = useState<number | null>(null);
  const [activeFacultySection, setActiveFacultySection] = useState('overview');
  const [activeStudentSection, setActiveStudentSection] = useState('overview');
  const [classrooms, setClassrooms] = useState<any[]>([]);
  const [selectedClassroomId, setSelectedClassroomId] = useState('');
  const [selectedStudentId, setSelectedStudentId] = useState('');
  const classroomsInitialized = useRef(false);

  useEffect(() => {
    if (!isAuthenticated) {
      router.push('/login');
      return;
    }

    fetchClassrooms();
    fetchExams();
    if (user?.role === 'Student') {
      fetchStudentAnalytics();
      fetchAssignments();
    } else {
      fetchTeacherAnalytics();
      fetchUploadedFiles();
      fetchAssignments();
    }
    const refreshTimer = window.setInterval(() => {
      if (user?.role === 'Student') {
        fetchStudentAnalytics();
        fetchAssignments();
      } else {
        fetchTeacherAnalytics();
        fetchAssignments();
      }
    }, 30000);
    return () => window.clearInterval(refreshTimer);
  }, [isAuthenticated, user?.role, router, selectedClassroomId, selectedStudentId]);

  const queryParams = new URLSearchParams();
  if (selectedClassroomId) queryParams.set('classroom_id', selectedClassroomId);
  if (selectedStudentId && user?.role !== 'Student') {
    queryParams.set('student_id', selectedStudentId);
  }
  const dashboardQuery = queryParams.toString()
    ? `?${queryParams.toString()}`
    : '';
  const classroomQuery = selectedClassroomId
    ? `?classroom_id=${selectedClassroomId}`
    : '';

  const fetchClassrooms = async () => {
    try {
      const res = await api.get('/classrooms');
      setClassrooms(res.data);
      if (!classroomsInitialized.current) {
        const firstClassroom = user?.role === 'Student'
          ? res.data.find((classroom: any) => classroom.joined)
          : res.data[0];
        if (firstClassroom) {
          setSelectedClassroomId(String(firstClassroom.id));
        }
        classroomsInitialized.current = true;
      }
    } catch (err) {
      console.error(err);
    }
  };

  const classroomStudents = Array.from(
    new Map(
      classrooms
        .flatMap((classroom) => classroom.students || [])
        .map((student) => [student.id, student])
    ).values()
  );

  const fetchExams = async () => {
    try {
      const res = await api.get(`/exams${classroomQuery}`);
      setExams(res.data);
    } catch (err) {
      console.error(err);
    }
  };

  const fetchStudentAnalytics = async () => {
    try {
      const res = await api.get(`/analytics/student${classroomQuery}`);
      setStudentAnalytics(res.data);
    } catch (err) {
      console.error(err);
    }
  };

  const fetchTeacherAnalytics = async () => {
    try {
      const res = await api.get(`/analytics/teacher${dashboardQuery}`);
      setTeacherAnalytics(res.data);
    } catch (err) {
      console.error(err);
    }
  };

  const fetchUploadedFiles = async () => {
    try {
      const res = await api.get('/rag/files');
      setUploadedFiles(res.data);
      if (res.data.length > 0) {
        setSelectedFileId(res.data[0].id);
      }
    } catch (err) {
      console.error(err);
    }
  };

  const fetchAssignments = async () => {
    try {
      const res = await api.get(`/assignments${classroomQuery}`);
      setAssignments(res.data);
      if (user?.role === 'Student') {
        const submissionsRes = await api.get('/assignments/student/submissions');
        setAssignmentSubmissions(submissionsRes.data);
      } else {
        const submissionsRes = await api.get('/assignments/teacher/submissions');
        setFacultyAssignmentSubmissions(submissionsRes.data);
      }
    } catch (err) {
      console.error(err);
    }
  };

  const handleCreateAssignment = async (e: React.FormEvent) => {
    e.preventDefault();
    setAssignmentCreating(true);
    try {
      await api.post('/assignments', {
        title: assignmentTitle,
        instructions: assignmentInstructions,
        reference_answer: assignmentReferenceAnswer || null,
        subject: assignmentSubject,
        topic: assignmentTopic,
        max_marks: assignmentMarks,
        due_date: assignmentDueDate ? new Date(assignmentDueDate).toISOString() : null,
        status: 'Published',
        classroom_id: selectedClassroomId ? Number(selectedClassroomId) : null,
      });
      setAssignmentTitle('');
      setAssignmentInstructions('');
      setAssignmentReferenceAnswer('');
      setAssignmentDueDate('');
      await fetchAssignments();
      alert('Assignment published successfully.');
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Could not publish assignment.');
    } finally {
      setAssignmentCreating(false);
    }
  };

  const handleSubmitAssignment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedAssignment || !assignmentAnswer.trim()) return;
    setAssignmentSubmitting(true);
    try {
      await api.post(`/assignments/${selectedAssignment.id}/submit`, {
        answer_text: assignmentAnswer,
      });
      setAssignmentAnswer('');
      setSelectedAssignment(null);
      await fetchAssignments();
      alert('Assignment submitted and analyzed. Your diagnostic feedback is now available below.');
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Could not submit assignment.');
    } finally {
      setAssignmentSubmitting(false);
    }
  };

  const toggleAssignmentSubmission = (submissionId: number) => {
    setExpandedAssignmentSubmissions((current) => {
      const next = new Set(current);
      if (next.has(submissionId)) {
        next.delete(submissionId);
      } else {
        next.add(submissionId);
      }
      return next;
    });
  };

  const handleRerunAssignmentEvaluation = async (submission: any) => {
    setRerunningAssignmentSubmissionId(submission.id);
    try {
      await api.post(`/assignments/${submission.assignment_id}/submissions/${submission.id}/rerun`);
      await Promise.all([fetchAssignments(), fetchTeacherAnalytics()]);
      alert('Assignment evaluation re-run successfully. Analytics have been updated.');
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Could not re-run assignment evaluation.');
    } finally {
      setRerunningAssignmentSubmissionId(null);
    }
  };

  const handleGenerateExam = async (e: React.FormEvent) => {
    e.preventDefault();
    setGenerating(true);
    try {
      const payload: any = {
        subject,
        topic,
        difficulty,
        num_questions: numQuestions,
        question_types: questionTypes,
        bloom_level: 'Apply',
        duration,
        language: 'English',
      };
      if (dueDate) {
        payload.due_date = new Date(dueDate).toISOString();
      }
      payload.classroom_id = selectedClassroomId ? Number(selectedClassroomId) : null;

      const res = await api.post('/exams/generate', payload);
      // Refresh
      fetchExams();
      fetchTeacherAnalytics();
      alert(`Exam "${res.data.title}" generated successfully!`);
    } catch (err) {
      alert('Error generating exam: ' + err);
    } finally {
      setGenerating(false);
    }
  };

  const handleStudentUploadSubmission = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!submittingAttemptId || !submissionDoc) {
      alert('Please select a file to submit.');
      return;
    }
    setUploadingSubmission(true);
    const formData = new FormData();
    formData.append('file', submissionDoc);
    if (submissionNotes) {
      formData.append('notes', submissionNotes);
    }

    try {
      await api.post(`/exams/attempts/${submittingAttemptId}/upload-submission`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      alert('Submission upload saved successfully!');
      setSubmittingAttemptId(null);
      setSubmissionDoc(null);
      setSubmissionNotes('');
      fetchStudentAnalytics();
    } catch (err: any) {
      alert('Submission failed: ' + (err.response?.data?.detail || err.message));
    } finally {
      setUploadingSubmission(false);
    }
  };

  const handleFacultyTriggerEvaluation = async (attemptId: number) => {
    setEvaluatingAttemptId(attemptId);
    try {
      const res = await api.post(`/exams/attempts/${attemptId}/evaluate`);
      alert(`Automated Evaluation Complete! Concept Understanding: ${res.data.concept_understanding_pct ?? 'N/A'}%`);
      fetchTeacherAnalytics();
    } catch (err: any) {
      alert('Evaluation failed: ' + (err.response?.data?.detail || err.message));
    } finally {
      setEvaluatingAttemptId(null);
    }
  };

  const handleFileUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!uploadFile) return;
    setUploading(true);
    const formData = new FormData();
    formData.append('file', uploadFile);

    try {
      await api.post('/rag/upload', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      alert('File processed and vector embeddings indexed!');
      setUploadFile(null);
      fetchUploadedFiles();
    } catch (err) {
      alert('Upload failed: ' + err);
    } finally {
      setUploading(false);
    }
  };

  const handleRAGGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFileId) {
      alert('Please upload/select a document first.');
      return;
    }
    setRagGenerating(true);
    const formData = new FormData();
    formData.append('file_id', selectedFileId);
    formData.append('subject', subject);
    formData.append('topic', topic);
    formData.append('difficulty', difficulty);
    formData.append('num_questions', numQuestions.toString());
    formData.append('duration', duration.toString());
    formData.append('question_types_raw', questionTypes.join(','));
    if (selectedClassroomId) {
      formData.append('classroom_id', selectedClassroomId);
    }

    try {
      const res = await api.post('/rag/generate-exam', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      fetchExams();
      alert(`Context-Aware Exam "${res.data.title}" generated successfully!`);
    } catch (err) {
      alert('RAG generation failed: ' + err);
    } finally {
      setRagGenerating(false);
    }
  };

  const handleStartExam = async (examId: number) => {
    try {
      const res = await api.post(`/exams/${examId}/attempt`);
      router.push(`/exam/${res.data.id}`);
    } catch (err) {
      alert('Could not start exam attempt');
    }
  };

  const toggleQType = (type: string) => {
    if (questionTypes.includes(type)) {
      if (questionTypes.length > 1) {
        setQuestionTypes(questionTypes.filter((t) => t !== type));
      }
    } else {
      setQuestionTypes([...questionTypes, type]);
    }
  };

  return (
    <div className="max-w-7xl mx-auto px-6 py-8 w-full">
      {/* Header bar */}
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4 mb-8">
        <div>
          <h1 className="text-3xl font-extrabold dark:text-white" style={{ fontFamily: 'Outfit' }}>
            System Dashboard
          </h1>
          <p className="text-slate-500 dark:text-slate-400">
            Welcome back, <span className="font-semibold text-blue-500">{user?.full_name}</span> ({user?.role})
          </p>
        </div>
        <button
          onClick={logout}
          className="px-4 py-2 bg-red-500/10 hover:bg-red-500/20 text-red-500 font-bold border border-red-500/30 rounded text-sm transition-all"
        >
          Sign Out
        </button>
      </div>

      <div className="mb-8 p-4 rounded-xl glass border border-purple-500/30 flex flex-col md:flex-row md:items-center gap-3">
        <label htmlFor="active-classroom" className="text-sm font-bold text-slate-600 dark:text-slate-300">
          Current classroom
        </label>
        <select
          id="active-classroom"
          value={selectedClassroomId}
          onChange={(e) => {
            setSelectedClassroomId(e.target.value);
            setSelectedStudentId('');
          }}
          className="flex-1 max-w-xl px-3 py-2 rounded border bg-white dark:bg-slate-800 border-slate-300 dark:border-slate-700 text-sm text-slate-900 dark:text-slate-100"
        >
          <option value="">
            {user?.role === 'Student' ? 'All joined classrooms' : 'All my classrooms'}
          </option>
          {classrooms
            .filter((classroom) => user?.role !== 'Student' || classroom.joined)
            .map((classroom) => (
              <option key={classroom.id} value={classroom.id}>
                {classroom.subject} · {classroom.name}
              </option>
            ))}
        </select>
        <button
          type="button"
          onClick={() => router.push('/dashboard/classrooms')}
          className="text-sm font-bold text-purple-600 dark:text-purple-300 hover:underline"
        >
          Manage classrooms
        </button>
        {user?.role !== 'Student' && (
          <select
            value={selectedStudentId}
            onChange={(e) => setSelectedStudentId(e.target.value)}
            className="flex-1 max-w-xl px-3 py-2 rounded border bg-white dark:bg-slate-800 border-slate-300 dark:border-slate-700 text-sm text-slate-900 dark:text-slate-100"
            aria-label="Filter analytics by student"
          >
            <option value="">All students</option>
            {classroomStudents
              .filter((student: any) =>
                !selectedClassroomId ||
                classrooms.find((classroom) => String(classroom.id) === selectedClassroomId)
                  ?.students?.some((member: any) => member.id === student.id)
              )
              .map((student: any) => (
                <option key={student.id} value={student.id}>
                  {student.full_name} ({student.email})
                </option>
              ))}
          </select>
        )}
      </div>

      {/* STUDENT DASHBOARD PANEL */}
      {user?.role === 'Student' && (
        <div className="space-y-8">
          <nav className="p-2 rounded-xl glass shadow-sm flex flex-wrap gap-2" aria-label="Student dashboard sections">
            {[
              ['overview', 'Overview'],
              ['feedback', 'Feedback & Progress'],
              ['submissions', 'My Submissions'],
              ['assignments', 'Assignments'],
              ['exams', 'Available Exams'],
            ].map(([section, label]) => (
              <button
                key={section}
                type="button"
                onClick={() => setActiveStudentSection(section)}
                className={`px-4 py-2 rounded-lg text-sm font-bold transition-colors ${
                  activeStudentSection === section
                    ? 'bg-blue-600 text-white shadow'
                    : 'text-slate-500 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
                }`}
              >
                {label}
              </button>
            ))}
            <button
              type="button"
              onClick={() => router.push('/dashboard/classrooms')}
              className="px-4 py-2 rounded-lg text-sm font-bold text-purple-600 dark:text-purple-300 hover:bg-purple-500/10 transition-colors"
            >
              Classrooms
            </button>
          </nav>

          {/* Top Cards row */}
          <div className={`${activeStudentSection === 'overview' ? '' : 'hidden'} grid grid-cols-1 md:grid-cols-2 gap-6`}>
            <div className="p-6 rounded-xl glass shadow-sm">
              <div className="text-xs uppercase tracking-wider font-bold text-slate-400">Tests Attempted</div>
              <div className="text-4xl font-extrabold mt-2 dark:text-white">{studentAnalytics?.total_attempts || 0}</div>
            </div>
            <div className="p-6 rounded-xl glass shadow-sm">
              <div className="text-xs uppercase tracking-wider font-bold text-slate-400">Avg. Concept Understanding</div>
              <div className="text-4xl font-extrabold mt-2 text-blue-500">
                {studentAnalytics?.concept_understanding_pct ?? studentAnalytics?.average_score ?? 0}%
              </div>
            </div>
          </div>

          {/* Diagnostic Learning Gap Alerts */}
          {studentAnalytics?.learning_gaps && studentAnalytics.learning_gaps.length > 0 && (
            <div className={`${activeStudentSection === 'feedback' ? '' : 'hidden'} p-6 rounded-xl border border-yellow-500/30 bg-yellow-500/5 shadow-sm space-y-3`}>
              <div className="flex items-center gap-2 text-yellow-500 font-bold text-base">
                <span className="text-xl">🎯</span>
                <h3>Targeted Diagnostic Feedback: Key Conceptual Learning Gaps</h3>
              </div>
              <p className="text-xs text-slate-400">
                Automated continuous academic improvement insights tailored from your latest assessment evaluations:
              </p>
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 pt-1">
                {studentAnalytics.learning_gaps.map((gap: any, i: number) => (
                  <div key={i} className="p-3.5 rounded-lg bg-slate-900/80 border border-yellow-500/20 text-xs space-y-1">
                    <div className="flex justify-between items-start">
                      <span className="font-bold text-white text-sm">{gap.topic}</span>
                      <span className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase ${
                        gap.severity === 'High' ? 'bg-red-500/20 text-red-400' : 'bg-yellow-500/20 text-yellow-400'
                      }`}>
                        {gap.severity} Priority
                      </span>
                    </div>
                    <div className="text-slate-300">{gap.gap_summary}</div>
                    <div className="text-blue-400 font-semibold pt-1">💡 Action: {gap.remediation_action}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className={`${activeStudentSection === 'overview' ? '' : 'hidden'} grid grid-cols-1 md:grid-cols-3 gap-8`}>
            {/* Chart */}
            <div className="md:col-span-2 p-6 rounded-xl glass shadow-sm flex flex-col justify-between">
              <h3 className="text-lg font-bold mb-4 dark:text-white">Score Progress Over Time</h3>
              <div className="h-64 w-full">
                {studentAnalytics?.score_history && studentAnalytics.score_history.length > 0 ? (
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={studentAnalytics.score_history}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
                      <XAxis dataKey="date" stroke="#94a3b8" />
                      <YAxis domain={[0, 100]} stroke="#94a3b8" />
                      <Tooltip contentStyle={{ backgroundColor: '#1e293b', border: 'none' }} />
                      <Line type="monotone" dataKey="percentage" stroke="#3b82f6" strokeWidth={3} activeDot={{ r: 8 }} />
                    </LineChart>
                  </ResponsiveContainer>
                ) : (
                  <div className="flex items-center justify-center h-full text-slate-500">
                    No completion history to plot.
                  </div>
                )}
              </div>
            </div>

            {/* Recommendations */}
            <div className="p-6 rounded-xl glass shadow-sm">
              <h3 className="text-lg font-bold mb-4 dark:text-white">AI Copilot Recommendations</h3>
              <div className="space-y-4">
                {studentAnalytics?.recommendations?.map((rec: string, i: number) => (
                  <div key={i} className="p-3 bg-blue-500/10 border border-blue-500/20 rounded text-sm text-blue-600 dark:text-blue-400 flex items-start space-x-2">
                    <span className="text-base mt-0.5">💡</span>
                    <span>{rec}</span>
                  </div>
                ))}
                
                {/* Weak topics lists */}
                {studentAnalytics?.weak_topics && studentAnalytics.weak_topics.length > 0 && (
                  <div className="mt-4">
                    <div className="text-xs uppercase tracking-wider font-bold text-slate-400 mb-2">Target revision topics:</div>
                    <div className="flex flex-wrap gap-2">
                      {studentAnalytics.weak_topics.map((t: string, idx: number) => (
                        <span key={idx} className="bg-red-500/15 border border-red-500/30 text-red-500 text-xs px-2.5 py-1 rounded font-bold uppercase">
                          ⚠️ {t}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>

          {studentAnalytics?.subject_performance?.length > 0 && (
            <div className={`${activeStudentSection === 'overview' ? '' : 'hidden'} p-6 rounded-xl glass shadow-sm`}>
              <h3 className="text-lg font-bold dark:text-white">Subject-Level Understanding</h3>
              <p className="text-xs text-slate-400 mb-4">Aggregated across evaluated exams and assignments.</p>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                {studentAnalytics.subject_performance.map((subject: any) => (
                  <div key={subject.subject} className="p-4 rounded-lg border border-slate-200 dark:border-slate-800">
                    <div className="font-bold dark:text-white">{subject.subject}</div>
                    <div className="text-2xl font-black text-blue-400 mt-1">{subject.concept_understanding_pct}%</div>
                    <div className="text-xs text-slate-500">Concept understanding · {subject.assessed_submissions} submissions</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Student Phase: Upload Submission Document Modal / Drawer */}
          {submittingAttemptId && (
            <div className={`${activeStudentSection === 'submissions' ? '' : 'hidden'} p-6 rounded-xl border border-blue-500/40 bg-blue-500/5 glass space-y-4`}>
              <div className="flex justify-between items-center">
                <h3 className="text-lg font-bold text-slate-900 dark:text-white">
                  📤 Upload Submission Document for Attempt #{submittingAttemptId}
                </h3>
                <button
                  onClick={() => setSubmittingAttemptId(null)}
                  className="text-xs font-bold px-3 py-1 bg-slate-800 text-slate-300 rounded hover:bg-slate-700"
                >
                  Cancel
                </button>
              </div>
              <form onSubmit={handleStudentUploadSubmission} className="space-y-4">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs uppercase font-bold text-slate-400 mb-1">Select File (PDF, DOCX, TXT)</label>
                    <input
                      type="file"
                      accept=".pdf,.docx,.txt"
                      onChange={(e) => setSubmissionDoc(e.target.files ? e.target.files[0] : null)}
                      className="w-full text-xs text-slate-300 file:mr-4 file:py-2 file:px-4 file:rounded file:border-0 file:text-xs file:font-semibold file:bg-blue-600 file:text-white hover:file:bg-blue-700 cursor-pointer"
                    />
                  </div>
                  <div>
                    <label className="block text-xs uppercase font-bold text-slate-400 mb-1">Submission Notes (Optional)</label>
                    <input
                      type="text"
                      value={submissionNotes}
                      onChange={(e) => setSubmissionNotes(e.target.value)}
                      placeholder="e.g. Solution includes diagrams for question 3"
                      className="w-full px-3 py-2 text-sm border rounded bg-white dark:bg-slate-800 border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100"
                    />
                  </div>
                </div>
                <button
                  type="submit"
                  disabled={uploadingSubmission}
                  className="px-5 py-2 bg-blue-600 hover:bg-blue-700 disabled:bg-blue-600/50 text-white font-bold rounded text-xs transition-all shadow"
                >
                  {uploadingSubmission ? 'Uploading Submission...' : 'Confirm Document Upload'}
                </button>
              </form>
            </div>
          )}

          {/* Student Phase: My Submissions, Marks & Diagnostic Feedback Hub */}
          <div className={`${activeStudentSection === 'submissions' || activeStudentSection === 'feedback' ? '' : 'hidden'} p-6 rounded-xl glass shadow-sm`}>
            <h3 className="text-lg font-bold mb-1 dark:text-white">My Submissions, Marks & Diagnostic Feedback</h3>
            <p className="text-xs text-slate-400 mb-4">Review evaluated marks, conceptual mastery %, attached documents, and targeted continuous improvement notes.</p>
            {studentAnalytics?.diagnostic_feedback && (
              <div className="mb-5 grid grid-cols-1 lg:grid-cols-3 gap-4">
                <div className="p-4 rounded-lg bg-blue-500/10 border border-blue-500/20">
                  <div className="text-[10px] uppercase tracking-wider font-bold text-blue-400 mb-1">Latest evaluation</div>
                  <div className="text-sm font-bold text-slate-900 dark:text-white">
                    {studentAnalytics.diagnostic_feedback.summary_verdict || 'Evaluation completed'}
                  </div>
                  <p className="text-xs text-slate-500 dark:text-slate-300 mt-2">
                    {studentAnalytics.diagnostic_feedback.targeted_feedback || 'No targeted feedback was generated.'}
                  </p>
                </div>
                <div className="lg:col-span-2 p-4 rounded-lg bg-yellow-500/10 border border-yellow-500/20">
                  <div className="text-[10px] uppercase tracking-wider font-bold text-yellow-500 mb-2">Actionable learning gaps</div>
                  {studentAnalytics.learning_gaps?.length ? (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                      {studentAnalytics.learning_gaps.map((gap: any, index: number) => (
                        <div key={index} className="text-xs">
                          <span className="font-bold text-slate-900 dark:text-white">{gap.topic}: </span>
                          <span className="text-slate-600 dark:text-slate-300">{gap.gap_summary}</span>
                          <div className="text-blue-500 mt-0.5">Next step: {gap.remediation_action}</div>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-slate-500">No learning gaps were detected in the latest evaluated submission.</p>
                  )}
                </div>
              </div>
            )}
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-400 uppercase font-semibold text-xs">
                    <th className="py-3 px-4">Exam Paper</th>
                    <th className="py-3 px-4">Subject</th>
                    <th className="py-3 px-4">Topic</th>
                    <th className="py-3 px-4">Submitted At</th>
                    <th className="py-3 px-4">Marks Obtained</th>
                    <th className="py-3 px-4">Concept Mastery %</th>
                    <th className="py-3 px-4">Attached Document</th>
                    <th className="py-3 px-4">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800 text-slate-700 dark:text-slate-300">
                  {studentAnalytics?.my_submissions && studentAnalytics.my_submissions.length > 0 ? (
                    studentAnalytics.my_submissions.map((sub: any) => (
                      <tr key={sub.attempt_id} className="hover:bg-slate-100/50 dark:hover:bg-slate-800/50 transition-colors">
                        <td className="py-3.5 px-4 font-semibold text-slate-900 dark:text-white">{sub.exam_title}</td>
                        <td className="py-3.5 px-4">{sub.subject}</td>
                        <td className="py-3.5 px-4">{sub.topic}</td>
                        <td className="py-3.5 px-4 text-xs font-mono text-slate-400">{sub.submitted_at}</td>
                        <td className="py-3.5 px-4 font-bold text-blue-400">{sub.score} / {sub.max_marks} pts</td>
                        <td className="py-3.5 px-4">
                          <span className={`px-2 py-0.5 rounded text-xs font-bold ${
                            (sub.concept_understanding_pct ?? sub.percentage) >= 80 ? 'bg-green-500/20 text-green-400' :
                            (sub.concept_understanding_pct ?? sub.percentage) >= 50 ? 'bg-yellow-500/20 text-yellow-400' :
                            'bg-red-500/20 text-red-400'
                          }`}>
                            {sub.concept_understanding_pct ?? sub.percentage}%
                          </span>
                        </td>
                        <td className="py-3.5 px-4">
                          {sub.attachment_filename ? (
                            <span className="text-xs font-mono text-slate-300">📎 {sub.attachment_filename}</span>
                          ) : (
                            <button
                              onClick={() => setSubmittingAttemptId(sub.attempt_id)}
                              className="text-xs font-bold text-blue-400 hover:text-blue-300 hover:underline"
                            >
                              + Attach Doc
                            </button>
                          )}
                        </td>
                        <td className="py-3.5 px-4 flex gap-2">
                          <div className="space-y-2 min-w-[220px]">
                            <span className={`inline-block px-2 py-0.5 rounded text-[10px] font-bold uppercase ${
                              sub.status === 'Evaluated' || sub.status === 'Completed'
                                ? 'bg-green-500/20 text-green-400'
                                : 'bg-yellow-500/20 text-yellow-400'
                            }`}>
                              {sub.status === 'Submitted' ? 'Awaiting faculty evaluation' : sub.status}
                            </span>
                            {sub.diagnostic_feedback?.targeted_feedback && (
                              <p className="text-[11px] text-slate-500 dark:text-slate-300">
                                {sub.diagnostic_feedback.targeted_feedback}
                              </p>
                            )}
                            {sub.evaluation_metadata?.mastery_analysis && (
                              <div className={`text-[10px] font-bold uppercase ${
                                sub.evaluation_metadata.mastery_analysis.fallback_used ? 'text-yellow-500' : 'text-green-500'
                              }`}>
                                {sub.evaluation_metadata.mastery_analysis.fallback_used
                                  ? 'Provisional: AI unavailable; faculty review required'
                                  : `AI evaluated by ${sub.evaluation_metadata.mastery_analysis.model}`}
                              </div>
                            )}
                            <button
                              onClick={() => router.push(`/result/${sub.attempt_id}`)}
                              className="px-3 py-1 bg-slate-800 hover:bg-slate-700 text-white font-semibold rounded text-xs transition-colors"
                            >
                              View Full Diagnostic Report
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan={8} className="py-6 text-center text-slate-500 text-xs">
                        No submissions yet. Complete an exam below to receive automated evaluation!
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* MANUAL ASSIGNMENTS SECTION */}
          <div className={`${activeStudentSection === 'assignments' ? '' : 'hidden'} p-6 rounded-xl glass shadow-sm`}>
            <div className="flex flex-col md:flex-row justify-between md:items-center gap-2 mb-4">
              <div>
                <h3 className="text-lg font-bold dark:text-white">Manual Assignments</h3>
                <p className="text-xs text-slate-400">Type and submit your answer, then review marks, concept mastery, and improvement guidance.</p>
              </div>
              <span className="text-xs font-bold uppercase tracking-wider text-purple-400">Student Phase</span>
            </div>
            {selectedAssignment && (
              <form onSubmit={handleSubmitAssignment} className="mb-5 p-4 rounded-lg border border-purple-500/30 bg-purple-500/5 space-y-3">
                <div className="flex justify-between gap-4">
                  <div>
                    <h4 className="font-bold dark:text-white">{selectedAssignment.title}</h4>
                    <p className="text-xs text-slate-400">{selectedAssignment.subject} · {selectedAssignment.topic}</p>
                  </div>
                  <button type="button" onClick={() => setSelectedAssignment(null)} className="text-xs text-slate-400 hover:text-white">Cancel</button>
                </div>
                <p className="text-sm text-slate-700 dark:text-slate-300 whitespace-pre-wrap">{selectedAssignment.instructions}</p>
                <textarea
                  value={assignmentAnswer}
                  onChange={(e) => setAssignmentAnswer(e.target.value)}
                  required
                  rows={8}
                  placeholder="Write your answer here..."
                  className="w-full px-3 py-2 text-sm rounded border bg-white dark:bg-slate-800 border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100"
                />
                <button type="submit" disabled={assignmentSubmitting} className="px-4 py-2 bg-purple-600 hover:bg-purple-700 disabled:opacity-50 text-white rounded text-xs font-bold">
                  {assignmentSubmitting ? 'Analyzing answer...' : 'Submit for AI Evaluation'}
                </button>
              </form>
            )}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {assignments.map((assignment) => {
                const submission = assignmentSubmissions.find((item) => item.assignment_id === assignment.id);
                return (
                  <div key={assignment.id} className="p-4 rounded-lg border border-slate-200 dark:border-slate-800 bg-white/5 space-y-3">
                    <div className="flex justify-between gap-3">
                      <div>
                        <h4 className="font-bold dark:text-white">{assignment.title}</h4>
                        <p className="text-xs text-slate-400">{assignment.subject} · {assignment.topic} · {assignment.max_marks} marks</p>
                      </div>
                      <span className={`h-fit px-2 py-0.5 rounded text-[10px] font-bold uppercase ${submission ? 'bg-green-500/20 text-green-400' : 'bg-yellow-500/20 text-yellow-400'}`}>
                        {submission ? 'Evaluated' : 'Pending'}
                      </span>
                    </div>
                    <p className="text-xs text-slate-500 dark:text-slate-300 line-clamp-3">{assignment.instructions}</p>
                    {submission ? (
                      <div className="text-xs space-y-2">
                        <div className="font-bold text-blue-400">{submission.score} / {assignment.max_marks} marks · {submission.concept_understanding_pct}% concept understanding</div>
                        <button
                          type="button"
                          onClick={() => toggleAssignmentSubmission(submission.id)}
                          className="text-left text-blue-600 dark:text-blue-400 font-bold hover:underline"
                        >
                          {expandedAssignmentSubmissions.has(submission.id) ? 'Hide submitted answer' : 'View submitted answer'}
                        </button>
                        {expandedAssignmentSubmissions.has(submission.id) && (
                          <div className="rounded-lg bg-slate-100 dark:bg-slate-800/80 p-3 text-slate-700 dark:text-slate-200 whitespace-pre-wrap break-words">
                            {submission.answer_text}
                          </div>
                        )}
                        {submission.feedback && <div className="text-slate-600 dark:text-slate-300">{submission.feedback}</div>}
                        {submission.diagnostic_feedback?.targeted_feedback && <div className="text-purple-400">Improvement: {submission.diagnostic_feedback.targeted_feedback}</div>}
                      </div>
                    ) : (
                      <button onClick={() => setSelectedAssignment(assignment)} className="px-3 py-1.5 bg-purple-600 hover:bg-purple-700 text-white rounded text-xs font-bold">Open Assignment</button>
                    )}
                  </div>
                );
              })}
              {assignments.length === 0 && <p className="text-sm text-slate-500">No manual assignments have been published yet.</p>}
            </div>
          </div>

          {/* AUTO-GENERATED EXAMS SECTION */}
          <div className={`${activeStudentSection === 'exams' ? '' : 'hidden'} p-6 rounded-xl glass shadow-sm`}>
            <h3 className="text-lg font-bold mb-1 dark:text-white">Auto-Generated Exams</h3>
            <p className="text-xs text-slate-400 mb-4">AI-generated timed assessments and automatic question evaluation.</p>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-400 uppercase font-semibold text-xs">
                    <th className="py-3 px-4">Exam Title</th>
                    <th className="py-3 px-4">Subject</th>
                    <th className="py-3 px-4">Topic</th>
                    <th className="py-3 px-4">Difficulty</th>
                    <th className="py-3 px-4">Duration</th>
                    <th className="py-3 px-4">Marks</th>
                    <th className="py-3 px-4">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800 text-slate-700 dark:text-slate-300">
                  {exams.length > 0 ? (
                    exams.map((exam) => (
                      <tr key={exam.id} className="hover:bg-slate-100/50 dark:hover:bg-slate-800/50 transition-colors">
                        <td className="py-3.5 px-4 font-semibold text-slate-900 dark:text-white">{exam.title}</td>
                        <td className="py-3.5 px-4">{exam.subject}</td>
                        <td className="py-3.5 px-4">{exam.topic}</td>
                        <td className="py-3.5 px-4">
                          <span className={`px-2 py-0.5 rounded text-xs font-bold uppercase ${
                            exam.difficulty === 'Easy' ? 'bg-green-500/20 text-green-400' :
                            exam.difficulty === 'Medium' ? 'bg-yellow-500/20 text-yellow-400' :
                            'bg-red-500/20 text-red-400'
                          }`}>
                            {exam.difficulty}
                          </span>
                        </td>
                        <td className="py-3.5 px-4">{exam.duration} mins</td>
                        <td className="py-3.5 px-4 font-semibold">{exam.max_marks} pts</td>
                        <td className="py-3.5 px-4 flex gap-2">
                          <button
                            onClick={() => handleStartExam(exam.id)}
                            className="px-3.5 py-1.5 bg-blue-500 hover:bg-blue-600 text-white font-semibold rounded text-xs transition-colors"
                          >
                            Start Exam
                          </button>
                        </td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan={7} className="py-8 text-center text-slate-500">
                        No active exams loaded. Tell your Teacher to generate some quizzes!
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* TEACHER/ADMIN DASHBOARD PANEL */}
      {user?.role !== 'Student' && (
        <div className="space-y-8">
          <nav className="p-2 rounded-xl glass shadow-sm flex flex-wrap gap-2" aria-label="Faculty dashboard sections">
            {[
              ['overview', 'Overview'],
              ['create', 'Create Exam'],
              ['assignments', 'Assignments'],
              ['analytics', 'Analytics'],
              ['submissions', 'Submissions'],
              ['exams', 'Exam Library'],
            ].map(([section, label]) => (
              <button
                key={section}
                type="button"
                onClick={() => setActiveFacultySection(section)}
                className={`px-4 py-2 rounded-lg text-sm font-bold transition-colors ${
                  activeFacultySection === section
                    ? 'bg-blue-600 text-white shadow'
                    : 'text-slate-500 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
                }`}
              >
                {label}
              </button>
            ))}
            <button
              type="button"
              onClick={() => router.push('/dashboard/classrooms')}
              className="px-4 py-2 rounded-lg text-sm font-bold text-purple-600 dark:text-purple-300 hover:bg-purple-500/10 transition-colors"
            >
              Classrooms
            </button>
          </nav>

          {/* Top row cards */}
          <div className={`${activeFacultySection === 'overview' ? '' : 'hidden'} grid grid-cols-1 md:grid-cols-4 gap-6`}>
            <div className="p-6 rounded-xl glass shadow-sm">
              <div className="text-xs uppercase tracking-wider font-bold text-slate-400">Total Exams Created</div>
              <div className="text-4xl font-extrabold mt-2 dark:text-white">{teacherAnalytics?.total_exams || 0}</div>
            </div>
            {teacherAnalytics?.subject_performance?.length > 0 && (
              <div className="p-6 rounded-xl glass shadow-sm">
                <h3 className="text-lg font-bold dark:text-white">Subject-Level Class Performance</h3>
                <p className="text-xs text-slate-400 mb-4">Average understanding across all evaluated exams and assignments.</p>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                  {teacherAnalytics.subject_performance.map((subject: any) => (
                    <div key={subject.subject} className="p-4 rounded-lg border border-slate-200 dark:border-slate-800">
                      <div className="font-bold dark:text-white">{subject.subject}</div>
                      <div className="text-2xl font-black text-blue-400 mt-1">{subject.concept_understanding_pct}%</div>
                      <div className="text-xs text-slate-500">Class understanding · {subject.assessed_submissions} submissions</div>
                    </div>
                  ))}
                </div>
              </div>
            )}
            <div className="p-6 rounded-xl glass shadow-sm">
              <div className="text-xs uppercase tracking-wider font-bold text-slate-400">Total Submissions</div>
              <div className="text-4xl font-extrabold mt-2 text-purple-500">{teacherAnalytics?.total_student_attempts || 0}</div>
            </div>
            <div className="p-6 rounded-xl glass shadow-sm">
              <div className="text-xs uppercase tracking-wider font-bold text-slate-400">Avg. Concept Understanding</div>
              <div className="text-4xl font-extrabold mt-2 text-blue-500">
                {teacherAnalytics?.average_concept_understanding_pct ?? teacherAnalytics?.average_class_score ?? 0}%
              </div>
            </div>
            <div className="p-6 rounded-xl glass shadow-sm">
              <div className="text-xs uppercase tracking-wider font-bold text-slate-400">Missed / Overdue</div>
              <div className="text-4xl font-extrabold mt-2 text-red-500">
                {teacherAnalytics?.overdue_count || 0}
              </div>
            </div>
          </div>

          {/* MANUAL ASSIGNMENTS SECTION */}
          <div className={`${activeFacultySection === 'assignments' ? '' : 'hidden'} p-6 rounded-xl glass shadow-sm`}>
            <div className="flex flex-col md:flex-row justify-between md:items-center gap-2 mb-4">
              <div>
                <h3 className="text-lg font-bold dark:text-white">Manual Assignments</h3>
                <p className="text-xs text-slate-400">Create a written task with an optional reference rubric. Students receive AI-scored diagnostic feedback after submission.</p>
              </div>
              <span className="text-xs font-bold uppercase tracking-wider text-purple-400">Faculty Phase</span>
            </div>
            <form onSubmit={handleCreateAssignment} className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-6">
              <input required value={assignmentTitle} onChange={(e) => setAssignmentTitle(e.target.value)} placeholder="Assignment title" className="px-3 py-2 text-sm rounded border bg-white dark:bg-slate-800 border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100" />
              <input required value={assignmentSubject} onChange={(e) => setAssignmentSubject(e.target.value)} placeholder="Subject" className="px-3 py-2 text-sm rounded border bg-white dark:bg-slate-800 border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100" />
              <input required value={assignmentTopic} onChange={(e) => setAssignmentTopic(e.target.value)} placeholder="Topic or concept" className="px-3 py-2 text-sm rounded border bg-white dark:bg-slate-800 border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100" />
              <div className="grid grid-cols-2 gap-3">
                <input required type="number" min="1" value={assignmentMarks} onChange={(e) => setAssignmentMarks(Number(e.target.value))} placeholder="Max marks" className="px-3 py-2 text-sm rounded border bg-white dark:bg-slate-800 border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100" />
                <input type="datetime-local" value={assignmentDueDate} onChange={(e) => setAssignmentDueDate(e.target.value)} className="px-2 py-2 text-xs rounded border bg-white dark:bg-slate-800 border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100" />
              </div>
              <textarea required value={assignmentInstructions} onChange={(e) => setAssignmentInstructions(e.target.value)} rows={5} placeholder="Assignment question and instructions for students" className="px-3 py-2 text-sm rounded border bg-white dark:bg-slate-800 border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100" />
              <textarea value={assignmentReferenceAnswer} onChange={(e) => setAssignmentReferenceAnswer(e.target.value)} rows={5} placeholder="Optional reference answer / marking rubric (not shown to students)" className="px-3 py-2 text-sm rounded border bg-white dark:bg-slate-800 border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100" />
              <button type="submit" disabled={assignmentCreating} className="md:col-span-2 py-2.5 bg-purple-600 hover:bg-purple-700 disabled:opacity-50 text-white rounded font-bold text-sm">
                {assignmentCreating ? 'Publishing assignment...' : 'Publish Manual Assignment'}
              </button>
            </form>
            <div className="space-y-3">
              {assignments.map((assignment) => (
                <div key={assignment.id} className="p-4 rounded-lg border border-slate-200 dark:border-slate-800 flex flex-col md:flex-row justify-between gap-3">
                  <div>
                    <div className="font-bold dark:text-white">{assignment.title}</div>
                    <div className="text-xs text-slate-400">{assignment.subject} · {assignment.topic} · Due {assignment.due_date ? new Date(assignment.due_date).toLocaleString() : 'No deadline'}</div>
                  </div>
                  <div className="text-xs font-bold text-purple-400">{assignment.status}</div>
                </div>
              ))}
              {assignments.length === 0 && <p className="text-sm text-slate-500">Create your first manual assignment above.</p>}
            </div>
            {facultyAssignmentSubmissions.length > 0 && (
              <div className="mt-6 pt-5 border-t border-slate-200 dark:border-slate-800">
                <h4 className="font-bold dark:text-white mb-3">Assignment Submissions & AI Diagnostics</h4>
                <div className="space-y-3">
                  {facultyAssignmentSubmissions.map((submission) => {
                    const assignment = assignments.find((item) => item.id === submission.assignment_id);
                    return (
                      <div key={submission.id} className="p-4 rounded-lg bg-slate-900/40 border border-slate-800">
                        <div className="flex flex-col md:flex-row justify-between gap-2">
                          <div>
                            <div className="font-bold text-slate-100">{assignment?.title || `Assignment #${submission.assignment_id}`}</div>
                            <div className="text-xs text-slate-400">Student #{submission.student_id} · {new Date(submission.submitted_at).toLocaleString()}</div>
                          </div>
                          <div className="text-sm font-bold text-blue-400">{submission.score} / {assignment?.max_marks || 100} · {submission.concept_understanding_pct}% understanding</div>
                        </div>
                        <button
                          type="button"
                          onClick={() => toggleAssignmentSubmission(submission.id)}
                          className="w-full text-left text-xs text-slate-300 mt-2 p-3 rounded border border-slate-700 hover:border-blue-500 hover:bg-slate-800/60 transition-colors"
                        >
                          <span className="block text-blue-300 font-bold">
                            {expandedAssignmentSubmissions.has(submission.id) ? 'Hide submitted answer' : 'View submitted answer'}
                          </span>
                        </button>
                        {expandedAssignmentSubmissions.has(submission.id) && (
                          <div className="text-xs text-slate-300 mt-2 p-3 rounded bg-slate-800/60 whitespace-pre-wrap break-words">
                            {submission.answer_text}
                          </div>
                        )}
                        <p className="text-xs text-purple-300 mt-2">{submission.feedback}</p>
                        {submission.diagnostic_feedback?.learning_gaps?.length > 0 && (
                          <div className="text-xs text-yellow-300 mt-1">
                            Learning gaps: {submission.diagnostic_feedback.learning_gaps.map((gap: any) => gap.topic).join(', ')}
                          </div>
                        )}
                        {(submission.evaluation_metadata?.answer_evaluation?.provisional === true ||
                          submission.evaluation_metadata?.mastery_analysis?.provisional === true) && (
                          <div className="mt-3 flex flex-col sm:flex-row sm:items-center gap-2">
                            <span className="text-xs text-amber-300">
                              AI was unavailable; this is a provisional evaluation.
                            </span>
                            <button
                              onClick={() => handleRerunAssignmentEvaluation(submission)}
                              disabled={rerunningAssignmentSubmissionId === submission.id}
                              className="px-3 py-1.5 bg-amber-600 hover:bg-amber-700 disabled:opacity-50 text-white rounded text-xs font-bold"
                            >
                              {rerunningAssignmentSubmissionId === submission.id ? 'Re-running...' : 'Re-run Evaluation'}
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </div>

          {/* AUTO-GENERATED EXAMS SECTION */}
          <div className="mb-[-1rem]">
            <h2 className="text-xl font-extrabold dark:text-white">Auto-Generated Exams</h2>
            <p className="text-xs text-slate-400">Use the AI generator below for structured, timed assessments.</p>
          </div>

          {teacherAnalytics?.assignments_breakdown?.length > 0 && (
            <div className="p-6 rounded-xl glass shadow-sm">
              <div className="flex justify-between items-center mb-4">
                <div>
                  <h3 className="text-lg font-bold dark:text-white">Manual Assignment Completeness</h3>
                  <p className="text-xs text-slate-400">Live submission coverage and average quality for faculty-created assignments.</p>
                </div>
                <span className="text-xs text-green-400 font-bold">Refreshes every 30s</span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {teacherAnalytics.assignments_breakdown.map((assignment: any) => (
                  <div key={assignment.assignment_id} className="p-4 rounded-lg border border-slate-200 dark:border-slate-800">
                    <div className="flex justify-between gap-3">
                      <span className="font-bold dark:text-white">{assignment.title}</span>
                      <span className={assignment.is_overdue ? 'text-red-400 font-bold text-xs' : 'text-slate-400 text-xs'}>
                        {assignment.is_overdue ? 'OVERDUE' : assignment.due_date || 'No deadline'}
                      </span>
                    </div>
                    <div className="text-xs text-slate-400 mt-1">{assignment.subject} · {assignment.topic}</div>
                    <div className="flex justify-between text-xs mt-3">
                      <span>{assignment.submissions_count}/{assignment.enrolled_count} submitted</span>
                      <span className="font-bold text-blue-400">{assignment.completeness_pct}% complete</span>
                    </div>
                    <div className="w-full h-2 bg-slate-800 rounded-full mt-2 overflow-hidden">
                      <div className="h-full bg-purple-500" style={{ width: `${Math.min(100, assignment.completeness_pct)}%` }} />
                    </div>
                    <div className="text-xs text-slate-500 mt-2">
                      {assignment.missed_count} missing · Class average: {assignment.average_score}/{assignment.max_marks}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Setup generator and PDF upload panel */}
          <div className={`${activeFacultySection === 'create' ? '' : 'hidden'} grid grid-cols-1 md:grid-cols-2 gap-8`}>
            {/* AI Generator form */}
            <div className="p-6 rounded-xl glass shadow-sm">
              <h3 className="text-lg font-bold mb-4 dark:text-white flex items-center space-x-2">
                <span>🤖</span> <span>LLM AI Exam generator</span>
              </h3>
              <form onSubmit={handleGenerateExam} className="space-y-4">
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs uppercase font-bold text-slate-400 mb-1">Subject</label>
                    <input
                      type="text"
                      value={subject}
                      onChange={(e) => setSubject(e.target.value)}
                      className="w-full px-3 py-2 text-sm border rounded bg-white dark:bg-slate-800 border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100"
                    />
                  </div>
                  <div>
                    <label className="block text-xs uppercase font-bold text-slate-400 mb-1">Topic</label>
                    <input
                      type="text"
                      value={topic}
                      onChange={(e) => setTopic(e.target.value)}
                      className="w-full px-3 py-2 text-sm border rounded bg-white dark:bg-slate-800 border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-4 gap-4">
                  <div>
                    <label className="block text-xs uppercase font-bold text-slate-400 mb-1">Difficulty</label>
                    <select
                      value={difficulty}
                      onChange={(e) => setDifficulty(e.target.value)}
                      className="w-full px-3 py-2 text-sm border rounded bg-white dark:bg-slate-800 border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100"
                    >
                      <option>Easy</option>
                      <option>Medium</option>
                      <option>Hard</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs uppercase font-bold text-slate-400 mb-1">Q Count</label>
                    <input
                      type="number"
                      value={numQuestions}
                      onChange={(e) => setNumQuestions(parseInt(e.target.value))}
                      className="w-full px-3 py-2 text-sm border rounded bg-white dark:bg-slate-800 border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100"
                    />
                  </div>
                  <div>
                    <label className="block text-xs uppercase font-bold text-slate-400 mb-1">Duration (Min)</label>
                    <input
                      type="number"
                      value={duration}
                      onChange={(e) => setDuration(parseInt(e.target.value))}
                      className="w-full px-3 py-2 text-sm border rounded bg-white dark:bg-slate-800 border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100"
                    />
                  </div>
                  <div>
                    <label className="block text-xs uppercase font-bold text-slate-400 mb-1">Due Deadline</label>
                    <input
                      type="datetime-local"
                      value={dueDate}
                      onChange={(e) => setDueDate(e.target.value)}
                      className="w-full px-2 py-2 text-xs border rounded bg-white dark:bg-slate-800 border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs uppercase font-bold text-slate-400 mb-1">Question Formats</label>
                  <div className="flex flex-wrap gap-2 mt-1">
                    {['MCQ', 'Theory', 'Coding', 'TrueFalse', 'FillInBlank'].map((t) => (
                      <button
                        key={t}
                        type="button"
                        onClick={() => toggleQType(t)}
                        className={`px-3 py-1.5 rounded text-xs font-bold transition-all border ${
                          questionTypes.includes(t)
                            ? 'bg-blue-500/20 text-blue-500 border-blue-500/40'
                            : 'border-slate-300 dark:border-slate-700 text-slate-500 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
                        }`}
                      >
                        {t}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="pt-2 flex space-x-2">
                  <button
                    type="submit"
                    disabled={generating}
                    className="flex-1 py-2.5 bg-blue-600 hover:bg-blue-700 disabled:bg-blue-600/50 text-white font-bold rounded shadow transition-all text-sm flex items-center justify-center"
                  >
                    {generating ? (
                      <span className="w-5 h-5 border-2 border-white border-t-transparent rounded-full animate-spin"></span>
                    ) : (
                      'Generate with AI'
                    )}
                  </button>
                  {uploadedFiles.length > 0 && (
                    <button
                      type="button"
                      onClick={handleRAGGenerate}
                      disabled={ragGenerating}
                      className="py-2.5 px-4 bg-purple-600 hover:bg-purple-700 disabled:bg-purple-600/50 text-white font-bold rounded shadow transition-all text-sm flex items-center justify-center"
                      title="Generates questions using contexts of document vectors"
                    >
                      {ragGenerating ? 'Generating...' : 'RAG Generate'}
                    </button>
                  )}
                </div>
              </form>
            </div>

            {/* RAG study material uploads */}
            <div className="p-6 rounded-xl glass shadow-sm flex flex-col justify-between">
              <div>
                <h3 className="text-lg font-bold mb-2 dark:text-white flex items-center space-x-2">
                  <span>📂</span> <span>RAG Document Corpus indexer</span>
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400 mb-4">
                  Upload PDF, DOCX, or text files. The server parses text chunks and saves vector indices locally.
                </p>

                <form onSubmit={handleFileUpload} className="space-y-4">
                  <div className="border-2 border-dashed border-slate-300 dark:border-slate-700 hover:border-blue-500 rounded-lg p-6 flex flex-col items-center justify-center text-center cursor-pointer transition-colors relative">
                    <input
                      type="file"
                      accept=".pdf,.docx,.txt"
                      onChange={(e) => setUploadFile(e.target.files ? e.target.files[0] : null)}
                      className="absolute inset-0 opacity-0 cursor-pointer"
                    />
                    <span className="text-3xl mb-1">📤</span>
                    <span className="text-xs font-semibold text-slate-400">
                      {uploadFile ? uploadFile.name : 'Select file (PDF, DOCX, TXT)'}
                    </span>
                  </div>

                  <button
                    type="submit"
                    disabled={!uploadFile || uploading}
                    className="w-full py-2 bg-purple-600 hover:bg-purple-700 disabled:bg-purple-600/20 disabled:text-slate-500 text-white font-bold rounded shadow transition-all text-sm flex items-center justify-center"
                  >
                    {uploading ? 'Processing & Indexing Vector Nodes...' : 'Upload & Build Embeddings'}
                  </button>
                </form>
              </div>

              {uploadedFiles.length > 0 && (
                <div className="mt-4 pt-4 border-t border-slate-200 dark:border-slate-800">
                  <label className="block text-xs uppercase font-bold text-slate-400 mb-1">Active File Index</label>
                  <select
                    value={selectedFileId}
                    onChange={(e) => setSelectedFileId(e.target.value)}
                    className="w-full px-3 py-2 text-sm border rounded bg-white dark:bg-slate-800 border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100"
                  >
                    {uploadedFiles.map((f) => (
                      <option key={f.id} value={f.id}>
                        {f.filename} ({f.file_type.toUpperCase()})
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>
          </div>

          {/* Real-Time Performance Analytics & Overdue Alerts */}
          {teacherAnalytics?.overdue_alerts && teacherAnalytics.overdue_alerts.length > 0 && (
            <div className={`${activeFacultySection === 'analytics' ? '' : 'hidden'} p-6 rounded-xl border border-red-500/30 bg-red-500/5 shadow-sm space-y-3`}>
              <div className="flex items-center gap-2 text-red-500 font-bold text-base">
                <span className="text-xl">🚨</span>
                <h3>Real-Time Diagnostic Alerts: Overdue / Missed Assessments</h3>
              </div>
              <p className="text-xs text-slate-400">
                The following students have missed their scheduled assignment deadlines and have critical submission gaps:
              </p>
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 pt-2">
                {teacherAnalytics.overdue_alerts.map((alert: any, idx: number) => (
                  <div key={idx} className="p-3.5 rounded-lg bg-slate-900/80 border border-red-500/30 space-y-1 text-xs">
                    <div className="flex justify-between items-start">
                      <span className="font-bold text-white text-sm">{alert.student_name}</span>
                      <span className="px-2 py-0.5 rounded text-[10px] font-black uppercase bg-red-500/20 text-red-400">
                        OVERDUE
                      </span>
                    </div>
                    <div className="text-slate-400 font-mono text-[11px]">{alert.student_email}</div>
                    <div className="text-blue-400 font-semibold pt-1">Exam: {alert.exam_title} ({alert.subject})</div>
                    <div className="text-slate-500 text-[11px]">Deadline: {alert.due_date || 'Past'}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Aggregated Quality Metrics & Topic Mastery Matrix */}
          {teacherAnalytics?.class_topic_mastery && teacherAnalytics.class_topic_mastery.length > 0 && (
            <div className={`${activeFacultySection === 'analytics' ? '' : 'hidden'} p-6 rounded-xl glass shadow-sm space-y-4`}>
              <div className="flex justify-between items-center">
                <div>
                  <h3 className="text-lg font-bold dark:text-white">Aggregated Quality Metrics: Topic Mastery & Concept Understanding</h3>
                  <p className="text-xs text-slate-400">Class-wide percentage-based breakdown of concept understanding per topic.</p>
                </div>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-4 gap-4">
                {teacherAnalytics.class_topic_mastery.map((tm: any, idx: number) => (
                  <div key={idx} className="p-4 rounded-xl bg-slate-900/50 border border-slate-800 space-y-2">
                    <div className="flex justify-between items-start">
                      <span className="font-bold text-slate-200 text-sm truncate max-w-[130px]">{tm.topic}</span>
                      <span className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase ${
                        tm.percentage >= 80 ? 'bg-green-500/20 text-green-400' :
                        tm.percentage >= 50 ? 'bg-yellow-500/20 text-yellow-400' :
                        'bg-red-500/20 text-red-400'
                      }`}>
                        {tm.mastery_level}
                      </span>
                    </div>
                    <div className="text-2xl font-black dark:text-white">{tm.percentage}%</div>
                    <div className="w-full bg-slate-800 h-2 rounded-full overflow-hidden">
                      <div
                        className={`h-full ${
                          tm.percentage >= 80 ? 'bg-green-500' :
                          tm.percentage >= 50 ? 'bg-yellow-500' :
                          'bg-red-500'
                        }`}
                        style={{ width: `${Math.min(100, tm.percentage)}%` }}
                      ></div>
                    </div>
                    <div className="text-[11px] text-slate-500">Based on {tm.samples} student submission(s)</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Submission Completeness & Tracking Roster */}
          <div className={`${activeFacultySection === 'analytics' ? '' : 'hidden'} p-6 rounded-xl glass shadow-sm`}>
            <h3 className="text-lg font-bold mb-1 dark:text-white">Submission Completeness Tracking</h3>
            <p className="text-xs text-slate-400 mb-4">Monitor cohort completion rates, deadline compliance, and missing assessments.</p>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-400 uppercase font-semibold text-xs">
                    <th className="py-3 px-4">Exam</th>
                    <th className="py-3 px-4">Subject</th>
                    <th className="py-3 px-4">Topic</th>
                    <th className="py-3 px-4">Deadline</th>
                    <th className="py-3 px-4">Completeness</th>
                    <th className="py-3 px-4">Submissions</th>
                    <th className="py-3 px-4">Missing</th>
                    <th className="py-3 px-4">Class Avg</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800 text-slate-700 dark:text-slate-300">
                  {teacherAnalytics?.exams_breakdown && teacherAnalytics.exams_breakdown.length > 0 ? (
                    teacherAnalytics.exams_breakdown.map((ex: any) => (
                      <tr key={ex.exam_id} className="hover:bg-slate-100/50 dark:hover:bg-slate-800/50 transition-colors">
                        <td className="py-3.5 px-4 font-semibold text-slate-900 dark:text-white">{ex.title}</td>
                        <td className="py-3.5 px-4">{ex.subject}</td>
                        <td className="py-3.5 px-4">{ex.topic}</td>
                        <td className="py-3.5 px-4 text-xs font-mono">
                          {ex.due_date ? (
                            <span className={ex.is_overdue ? 'text-red-400 font-bold' : 'text-slate-400'}>
                              {ex.due_date} {ex.is_overdue && '⚠️'}
                            </span>
                          ) : (
                            <span className="text-slate-500">Flexible</span>
                          )}
                        </td>
                        <td className="py-3.5 px-4">
                          <div className="flex items-center gap-2">
                            <span className="font-bold text-xs">{ex.completeness_pct}%</span>
                            <div className="w-16 bg-slate-800 h-1.5 rounded-full overflow-hidden">
                              <div
                                className="bg-blue-500 h-full"
                                style={{ width: `${Math.min(100, ex.completeness_pct)}%` }}
                              ></div>
                            </div>
                          </div>
                        </td>
                        <td className="py-3.5 px-4 font-semibold text-green-400">{ex.attempts_count}</td>
                        <td className="py-3.5 px-4">
                          <span className={ex.missed_count > 0 ? 'text-red-400 font-bold' : 'text-slate-400'}>
                            {ex.missed_count}
                          </span>
                        </td>
                        <td className="py-3.5 px-4 font-bold text-blue-400">{ex.average_score} pts</td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan={8} className="py-6 text-center text-slate-500 text-xs">
                        No exam records found.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* Student Submissions & AI-Driven Evaluation Roster */}
          <div className={`${activeFacultySection === 'submissions' ? '' : 'hidden'} p-6 rounded-xl glass shadow-sm`}>
            <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-2 mb-4">
              <div>
                <h3 className="text-lg font-bold dark:text-white">Individual Student Submissions & Evaluation Hub</h3>
                <p className="text-xs text-slate-400">Trigger AI evaluation agent, review concept understanding %, and inspect attached documents.</p>
              </div>
            </div>
            <div className="space-y-4">
              {teacherAnalytics?.submissions_roster && teacherAnalytics.submissions_roster.length > 0 ? (
                teacherAnalytics.submissions_roster.map((sub: any) => {
                  const masteryEntries = normalizeTopicMasteryEntries(sub.topic_mastery);
                  const learningGaps = sub.diagnostic_feedback?.learning_gaps || [];
                  const attemptId = sub.attempt_id;
                  return (
                    <article key={`${sub.submission_type || 'exam'}-${attemptId || sub.submission_id}`} className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white/5 p-5 space-y-4">
                      <div className="flex flex-col lg:flex-row justify-between gap-4">
                        <div>
                          <h4 className="font-bold text-slate-900 dark:text-white">{sub.student_name}</h4>
                          <p className="text-xs text-slate-500 font-mono">{sub.student_email}</p>
                          <p className="text-sm font-semibold text-slate-700 dark:text-slate-200 mt-2">{sub.exam_title}</p>
                          <p className="text-xs text-slate-500">{sub.subject} · {sub.topic} · {sub.submitted_at}</p>
                        </div>
                        <div className="flex flex-wrap items-start gap-2 text-xs">
                          <span className="px-2 py-1 rounded bg-slate-800 text-slate-300 font-bold uppercase">{sub.status}</span>
                          <span className="px-2 py-1 rounded bg-blue-500/15 text-blue-400 font-bold">
                            Score: {sub.score !== null && sub.score !== undefined ? `${sub.score}/${sub.max_marks}` : 'Pending'}
                          </span>
                          <span className="px-2 py-1 rounded bg-purple-500/15 text-purple-400 font-bold">
                            Concept: {sub.concept_understanding_pct ?? 'Pending'}{sub.concept_understanding_pct !== null && sub.concept_understanding_pct !== undefined ? '%' : ''}
                          </span>
                          {sub.evaluation_metadata?.mastery_analysis?.provisional && (
                            <span className="px-2 py-1 rounded bg-yellow-500/15 text-yellow-500 font-bold">
                              Provisional
                            </span>
                          )}
                        </div>
                      </div>

                      {sub.attachment_filename && (
                        <div className="text-xs text-blue-400">📄 {sub.attachment_filename}</div>
                      )}
                      {sub.submission_notes && (
                        <div className="text-xs text-slate-400">Notes: {sub.submission_notes}</div>
                      )}

                      {sub.diagnostic_feedback ? (
                        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
                          {sub.evaluation_metadata?.mastery_analysis?.provisional && (
                            <div className="lg:col-span-3 p-3 rounded-lg bg-yellow-500/10 border border-yellow-500/20 text-xs text-yellow-500">
                              AI provider unavailable. Mastery and learning-gap values are score-based heuristic signals, not confirmed student-specific diagnoses. Faculty review is required.
                            </div>
                          )}
                          <div className="p-4 rounded-lg bg-blue-500/5 border border-blue-500/20">
                            <div className="text-xs uppercase font-bold text-blue-400 mb-2">Summary verdict</div>
                            <p className="text-sm text-slate-700 dark:text-slate-200">{sub.diagnostic_feedback.summary_verdict || 'No verdict recorded.'}</p>
                            <p className="text-xs text-slate-500 mt-3">{sub.diagnostic_feedback.targeted_feedback || 'No targeted feedback recorded.'}</p>
                          </div>
                          <div className="p-4 rounded-lg bg-purple-500/5 border border-purple-500/20">
                            <div className="text-xs uppercase font-bold text-purple-400 mb-2">Topic mastery</div>
                            {masteryEntries.length > 0 ? (
                              <div className="space-y-2">
                                {masteryEntries.map(([topicName, mastery]: [string, any]) => (
                                  <div key={topicName} className="flex justify-between gap-3 text-xs">
                                    <span className="text-slate-600 dark:text-slate-300 truncate">{topicName}</span>
                                    <span className="font-bold text-purple-400">{mastery.percentage ?? 0}% · {mastery.mastery_level || 'Evaluated'}</span>
                                  </div>
                                ))}
                              </div>
                            ) : (
                              <p className="text-xs text-slate-500">No topic mastery recorded.</p>
                            )}
                          </div>
                          <div className="p-4 rounded-lg bg-yellow-500/5 border border-yellow-500/20">
                            <div className="text-xs uppercase font-bold text-yellow-500 mb-2">Learning gaps</div>
                            {learningGaps.length > 0 ? (
                              <div className="space-y-2">
                                {learningGaps.map((gap: any, index: number) => (
                                  <div key={`${gap.topic}-${index}`} className="text-xs">
                                    <div className="font-bold text-slate-700 dark:text-slate-200">{gap.topic} · {gap.severity}</div>
                                    <div className="text-slate-500">{gap.gap_summary}</div>
                                    <div className="text-blue-400 mt-0.5">Next: {gap.remediation_action}</div>
                                  </div>
                                ))}
                              </div>
                            ) : (
                              <p className="text-xs text-slate-500">No learning gaps recorded.</p>
                            )}
                          </div>
                        </div>
                      ) : (
                        <div className="p-3 rounded-lg bg-yellow-500/5 border border-yellow-500/20 text-xs text-yellow-500">
                          This submission has not been analyzed yet.
                        </div>
                      )}

                      {attemptId && (
                        <button
                          onClick={() => handleFacultyTriggerEvaluation(attemptId)}
                          disabled={evaluatingAttemptId === attemptId}
                          className="px-3 py-1.5 bg-blue-600 hover:bg-blue-700 disabled:bg-blue-600/50 text-white rounded text-xs font-bold transition-all shadow"
                        >
                          {evaluatingAttemptId === attemptId ? 'Evaluating...' : 'Re-run Evaluation'}
                        </button>
                      )}
                    </article>
                  );
                })
              ) : (
                <p className="py-6 text-center text-slate-500 text-xs">No student submissions recorded yet.</p>
              )}
            </div>
          </div>

          {/* Exam listings breakdown */}
          <div className={`${activeFacultySection === 'exams' ? '' : 'hidden'} p-6 rounded-xl glass shadow-sm`}>
            <h3 className="text-lg font-bold mb-4 dark:text-white">Active Exam Papers</h3>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-400 uppercase font-semibold text-xs">
                    <th className="py-3 px-4">Exam ID</th>
                    <th className="py-3 px-4">Exam Title</th>
                    <th className="py-3 px-4">Subject</th>
                    <th className="py-3 px-4">Topic</th>
                    <th className="py-3 px-4">Difficulty</th>
                    <th className="py-3 px-4">Duration</th>
                    <th className="py-3 px-4">Marks</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800 text-slate-700 dark:text-slate-300">
                  {exams.length > 0 ? (
                    exams.map((exam) => (
                      <tr key={exam.id} className="hover:bg-slate-100/50 dark:hover:bg-slate-800/50 transition-colors">
                        <td className="py-3 px-4 font-mono">#{exam.id}</td>
                        <td className="py-3.5 px-4 font-semibold text-slate-900 dark:text-white">{exam.title}</td>
                        <td className="py-3.5 px-4">{exam.subject}</td>
                        <td className="py-3.5 px-4">{exam.topic.length > 40 ? exam.topic.substring(0, 40) + '...' : exam.topic}</td>
                        <td className="py-3.5 px-4">
                          <span className={`px-2 py-0.5 rounded text-xs font-bold uppercase ${
                            exam.difficulty === 'Easy' ? 'bg-green-500/20 text-green-400' :
                            exam.difficulty === 'Medium' ? 'bg-yellow-500/20 text-yellow-400' :
                            'bg-red-500/20 text-red-400'
                          }`}>
                            {exam.difficulty}
                          </span>
                        </td>
                        <td className="py-3.5 px-4">{exam.duration} mins</td>
                        <td className="py-3.5 px-4 font-semibold">{exam.max_marks} pts</td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan={7} className="py-8 text-center text-slate-500">
                        No exams generated yet. Formulate options in the generator to launch your first exam.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
