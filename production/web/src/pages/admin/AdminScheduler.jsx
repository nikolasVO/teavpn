import { useState, useEffect } from "react";
import axios from "axios";
import { motion } from "framer-motion";
import { Clock, Play, RefreshCw, CheckCircle, XCircle, Calendar, Bell, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "../../components/ui/card";
import { Button } from "../../components/ui/button";
import { Badge } from "../../components/ui/badge";
import { Skeleton } from "../../components/ui/skeleton";
import { AdminLayout } from "./AdminDashboard";
import { API } from "../../App";

const AdminScheduler = () => {
  const [status, setStatus] = useState(null);
  const [loading, setLoading] = useState(true);
  const [runningJob, setRunningJob] = useState(null);

  useEffect(() => {
    fetchStatus();
  }, []);

  const fetchStatus = async () => {
    try {
      const response = await axios.get(`${API}/scheduler/status`);
      setStatus(response.data);
    } catch (error) {
      console.error("Scheduler status error:", error);
      if (error.response?.status !== 401) {
        toast.error("Failed to load scheduler status");
      }
    } finally {
      setLoading(false);
    }
  };

  const handleRunJob = async (jobId) => {
    setRunningJob(jobId);
    try {
      await axios.post(`${API}/scheduler/run/${jobId}`);
      toast.success("Job executed successfully!");
      await fetchStatus();
    } catch (error) {
      toast.error(error.response?.data?.detail || "Failed to run job");
    } finally {
      setRunningJob(null);
    }
  };

  const getJobIcon = (jobId) => {
    if (jobId.includes('expir')) return Bell;
    if (jobId.includes('cleanup')) return Trash2;
    return Clock;
  };

  const getJobDescription = (jobId) => {
    const descriptions = {
      'check_expiring_certs': 'Проверяет сертификаты, срок которых истекает через 7, 3 или 1 день, и отправляет уведомления в Telegram',
      'expire_certs': 'Автоматически помечает истёкшие сертификаты как expired и уведомляет пользователей',
      'cleanup_orders': 'Удаляет старые неоплаченные заказы (старше 7 дней)',
      'initial_check_expiring': 'Первоначальная проверка при запуске сервера',
      'initial_expire': 'Первоначальное истечение сертификатов при запуске'
    };
    return descriptions[jobId] || 'Scheduled task';
  };

  const formatNextRun = (isoDate) => {
    if (!isoDate) return '-';
    const date = new Date(isoDate);
    const now = new Date();
    const diffMs = date - now;
    const diffMins = Math.floor(diffMs / 60000);
    const diffHours = Math.floor(diffMs / 3600000);

    if (diffMins < 1) return 'Сейчас';
    if (diffMins < 60) return `Через ${diffMins} мин`;
    if (diffHours < 24) return `Через ${diffHours} ч`;
    return date.toLocaleDateString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  };

  if (loading) {
    return (
      <AdminLayout title="Scheduler">
        <div className="space-y-6">
          <Skeleton className="h-32" />
          <Skeleton className="h-48" />
        </div>
      </AdminLayout>
    );
  }

  return (
    <AdminLayout title="Certificate Scheduler">
      <div className="space-y-6">
        {/* Status Card */}
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }}>
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className={`w-12 h-12 rounded-xl flex items-center justify-center ${status?.running ? 'bg-green-500/10' : 'bg-red-500/10'}`}>
                    <Clock className={`w-6 h-6 ${status?.running ? 'text-green-500' : 'text-red-500'}`} />
                  </div>
                  <div>
                    <CardTitle>Scheduler Status</CardTitle>
                    <CardDescription>Автоматические задачи для сертификатов</CardDescription>
                  </div>
                </div>
                <div className="flex items-center gap-3">
                  <Badge variant={status?.running ? "default" : "destructive"} className="text-sm">
                    {status?.running ? (
                      <><CheckCircle className="w-3 h-3 mr-1" /> Running</>
                    ) : (
                      <><XCircle className="w-3 h-3 mr-1" /> Stopped</>
                    )}
                  </Badge>
                  <Button variant="ghost" size="icon" onClick={fetchStatus}>
                    <RefreshCw className="w-4 h-4" />
                  </Button>
                </div>
              </div>
            </CardHeader>
          </Card>
        </motion.div>

        {/* Jobs List */}
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 }}>
          <Card>
            <CardHeader>
              <CardTitle className="text-lg">Scheduled Jobs</CardTitle>
              <CardDescription>Активные задачи планировщика</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {status?.jobs?.length > 0 ? (
                status.jobs.map((job, index) => {
                  const JobIcon = getJobIcon(job.id);
                  const isInitialJob = job.id.includes('initial');

                  return (
                    <motion.div
                      key={job.id}
                      initial={{ opacity: 0, x: -20 }}
                      animate={{ opacity: 1, x: 0 }}
                      transition={{ delay: index * 0.05 }}
                      className={`p-4 rounded-xl border ${isInitialJob ? 'bg-muted/30 border-muted' : 'bg-card border-border'}`}
                    >
                      <div className="flex items-start justify-between gap-4">
                        <div className="flex items-start gap-3 flex-1">
                          <div className={`w-10 h-10 rounded-lg flex items-center justify-center ${isInitialJob ? 'bg-muted' : 'bg-primary/10'}`}>
                            <JobIcon className={`w-5 h-5 ${isInitialJob ? 'text-muted-foreground' : 'text-primary'}`} />
                          </div>
                          <div className="flex-1 min-w-0">
                            <p className="font-medium text-sm">{job.name}</p>
                            <p className="text-xs text-muted-foreground mt-1">
                              {getJobDescription(job.id)}
                            </p>
                            <div className="flex items-center gap-4 mt-2">
                              <div className="flex items-center gap-1 text-xs text-muted-foreground">
                                <Calendar className="w-3 h-3" />
                                <span>Next: {formatNextRun(job.next_run)}</span>
                              </div>
                              <code className="text-xs bg-muted px-2 py-0.5 rounded">{job.trigger}</code>
                            </div>
                          </div>
                        </div>

                        {!isInitialJob && (
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => handleRunJob(job.id)}
                            disabled={runningJob === job.id}
                          >
                            {runningJob === job.id ? (
                              <RefreshCw className="w-4 h-4 animate-spin" />
                            ) : (
                              <Play className="w-4 h-4" />
                            )}
                            <span className="ml-1">Run Now</span>
                          </Button>
                        )}
                      </div>
                    </motion.div>
                  );
                })
              ) : (
                <div className="text-center py-8 text-muted-foreground">
                  <Clock className="w-12 h-12 mx-auto mb-4 opacity-50" />
                  <p>No scheduled jobs</p>
                </div>
              )}
            </CardContent>
          </Card>
        </motion.div>

        {/* Info Card */}
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2 }}>
          <Card>
            <CardHeader>
              <CardTitle className="text-lg">Notification Schedule</CardTitle>
              <CardDescription>Когда отправляются уведомления пользователям</CardDescription>
            </CardHeader>
            <CardContent>
              <div className="space-y-3">
                {[
                  { days: 7, emoji: "📅", label: "За 7 дней", desc: "Первое напоминание о скором истечении" },
                  { days: 3, emoji: "⏰", label: "За 3 дня", desc: "Второе напоминание, более срочное" },
                  { days: 1, emoji: "⚠️", label: "За 1 день", desc: "Последнее предупреждение" },
                  { days: 0, emoji: "🚫", label: "После истечения", desc: "Уведомление о прекращении доступа" },
                ].map((item) => (
                  <div key={item.days} className="flex items-center gap-3 p-3 rounded-lg bg-muted/30">
                    <span className="text-2xl">{item.emoji}</span>
                    <div>
                      <p className="font-medium text-sm">{item.label}</p>
                      <p className="text-xs text-muted-foreground">{item.desc}</p>
                    </div>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </motion.div>
      </div>
    </AdminLayout>
  );
};

export default AdminScheduler;
