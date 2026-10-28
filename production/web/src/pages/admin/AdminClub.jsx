import { useState, useEffect, useRef, useCallback } from "react";
import axios from "axios";
import { motion } from "framer-motion";
import {
  Users, Shield, AlertTriangle, Star, Search, Filter,
  UserX, UserCheck, Eye, ChevronDown, RefreshCw, Network
} from "lucide-react";
import { toast } from "sonner";
import ForceGraph2D from "react-force-graph-2d";

import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "../../components/ui/card";
import { Button } from "../../components/ui/button";
import { Badge } from "../../components/ui/badge";
import { Input } from "../../components/ui/input";
import { Skeleton } from "../../components/ui/skeleton";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../../components/ui/select";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "../../components/ui/dialog";
import { Textarea } from "../../components/ui/textarea";
import { AdminLayout } from "./AdminDashboard";
import { API, useAdminAuth } from "../../App";

const AdminClub = () => {
  const { adminToken } = useAdminAuth();
  const [stats, setStats] = useState(null);
  const [members, setMembers] = useState([]);
  const [graphData, setGraphData] = useState({ nodes: [], links: [] });
  const [loading, setLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");
  const [filterLevel, setFilterLevel] = useState("all");
  const [showGraph, setShowGraph] = useState(false);

  // Violation dialog
  const [violationDialog, setViolationDialog] = useState(false);
  const [selectedMember, setSelectedMember] = useState(null);
  const [violationType, setViolationType] = useState("abuse");
  const [violationDesc, setViolationDesc] = useState("");
  const [violationAction, setViolationAction] = useState("warning");
  const [submittingViolation, setSubmittingViolation] = useState(false);

  const graphRef = useRef();

  useEffect(() => {
    if (adminToken) {
      axios.defaults.headers.common['Authorization'] = `Bearer ${adminToken}`;
      fetchData();
    }
  }, [adminToken]);

  const fetchData = async () => {
    try {
      const [statsRes, membersRes, graphRes] = await Promise.all([
        axios.get(`${API}/admin/club/stats`),
        axios.get(`${API}/admin/club/members`),
        axios.get(`${API}/admin/club/graph`).catch(() => ({ data: { nodes: [], edges: [] } }))
      ]);

      setStats(statsRes.data);
      setMembers(membersRes.data);
      setGraphData(graphRes.data);
    } catch (err) {
      console.error("Failed to fetch club data:", err);
      toast.error("Failed to load club data");
    } finally {
      setLoading(false);
    }
  };

  const openViolationDialog = (member) => {
    setSelectedMember(member);
    setViolationType("abuse");
    setViolationDesc("");
    setViolationAction("warning");
    setViolationDialog(true);
  };

  const submitViolation = async () => {
    if (!violationDesc) {
      toast.error("Please describe the violation");
      return;
    }

    setSubmittingViolation(true);
    try {
      const response = await axios.post(`${API}/admin/club/violations`, {
        user_id: selectedMember.id,
        violation_type: violationType,
        description: violationDesc,
        action: violationAction
      });

      toast.success(
        response.data.guarantor_punished
          ? `Violation recorded. Guarantor ${response.data.guarantor_name} also banned.`
          : "Violation recorded"
      );

      setViolationDialog(false);
      fetchData();
    } catch (err) {
      toast.error(err.response?.data?.detail || "Failed to record violation");
    } finally {
      setSubmittingViolation(false);
    }
  };

  const updateTrustLevel = async (userId, newLevel) => {
    try {
      await axios.post(`${API}/admin/club/update-trust-level?user_id=${userId}&trust_level=${newLevel}`);
      toast.success("Trust level updated");
      fetchData();
    } catch (err) {
      toast.error("Failed to update trust level");
    }
  };

  const filteredMembers = members.filter(m => {
    const searchLower = searchQuery.toLowerCase();
    const matchesSearch = !searchQuery ||
                         (m.full_name?.toLowerCase().includes(searchLower)) ||
                         (m.first_name?.toLowerCase().includes(searchLower)) ||
                         (m.email?.toLowerCase().includes(searchLower)) ||
                         (m.phone?.includes(searchQuery)) ||
                         (m.username?.toLowerCase().includes(searchLower));
    const matchesLevel = filterLevel === "all" || m.trust_level === filterLevel;
    return matchesSearch && matchesLevel;
  });

  const getNodeColor = useCallback((node) => {
    const colors = {
      vip: "#f59e0b",
      trusted: "#22c55e",
      member: "#3b82f6",
      newcomer: "#6b7280"
    };
    if (node.status === "banned") return "#ef4444";
    return colors[node.trust_level] || colors.newcomer;
  }, []);

  if (loading) {
    return (
      <AdminLayout title="TEA CLUB">
        <div className="space-y-6">
          <Skeleton className="h-32" />
          <Skeleton className="h-96" />
        </div>
      </AdminLayout>
    );
  }

  return (
    <AdminLayout title="TEA CLUB Members">
      <div className="space-y-6">
        {/* Stats */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <Card>
            <CardContent className="pt-6">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-blue-500/10 flex items-center justify-center">
                  <Users className="w-5 h-5 text-blue-500" />
                </div>
                <div>
                  <p className="text-2xl font-bold">{stats?.active_members}</p>
                  <p className="text-xs text-muted-foreground">Active Members</p>
                </div>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="pt-6">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-amber-500/10 flex items-center justify-center">
                  <Star className="w-5 h-5 text-amber-500" />
                </div>
                <div>
                  <p className="text-2xl font-bold">{stats?.by_trust_level?.vip || 0}</p>
                  <p className="text-xs text-muted-foreground">VIP Members</p>
                </div>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="pt-6">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-red-500/10 flex items-center justify-center">
                  <UserX className="w-5 h-5 text-red-500" />
                </div>
                <div>
                  <p className="text-2xl font-bold">{stats?.banned_members}</p>
                  <p className="text-xs text-muted-foreground">Banned</p>
                </div>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="pt-6">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-purple-500/10 flex items-center justify-center">
                  <AlertTriangle className="w-5 h-5 text-purple-500" />
                </div>
                <div>
                  <p className="text-2xl font-bold">{stats?.total_violations}</p>
                  <p className="text-xs text-muted-foreground">Violations</p>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>

        {/* Graph Toggle */}
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <div>
                <CardTitle className="text-lg flex items-center gap-2">
                  <Network className="w-5 h-5" />
                  Members Network Graph
                </CardTitle>
                <CardDescription>Visual map of member relationships</CardDescription>
              </div>
              <Button
                variant={showGraph ? "default" : "outline"}
                onClick={() => setShowGraph(!showGraph)}
              >
                <Eye className="w-4 h-4 mr-2" />
                {showGraph ? "Hide Graph" : "Show Graph"}
              </Button>
            </div>
          </CardHeader>

          {showGraph && (
            <CardContent>
              <div className="h-[500px] rounded-xl overflow-hidden bg-muted/30 border">
                <ForceGraph2D
                  ref={graphRef}
                  graphData={graphData}
                  nodeLabel={node => `${node.name} (${node.trust_level})`}
                  nodeColor={getNodeColor}
                  nodeRelSize={8}
                  linkColor={() => "#94a3b8"}
                  linkWidth={1}
                  linkDirectionalArrowLength={4}
                  linkDirectionalArrowRelPos={1}
                  onNodeClick={(node) => {
                    const member = members.find(m => m.id === node.id);
                    if (member) openViolationDialog(member);
                  }}
                  nodeCanvasObject={(node, ctx, globalScale) => {
                    const label = node.name?.split(' ')[0] || '?';
                    const fontSize = 12/globalScale;
                    ctx.font = `${fontSize}px Sans-Serif`;

                    // Draw node
                    ctx.beginPath();
                    ctx.arc(node.x, node.y, 5, 0, 2 * Math.PI);
                    ctx.fillStyle = getNodeColor(node);
                    ctx.fill();

                    // Draw label
                    ctx.textAlign = 'center';
                    ctx.textBaseline = 'middle';
                    ctx.fillStyle = '#64748b';
                    ctx.fillText(label, node.x, node.y + 10);
                  }}
                />
              </div>
              <div className="flex gap-4 mt-4 justify-center">
                <div className="flex items-center gap-2">
                  <div className="w-3 h-3 rounded-full bg-amber-500" />
                  <span className="text-xs">VIP</span>
                </div>
                <div className="flex items-center gap-2">
                  <div className="w-3 h-3 rounded-full bg-green-500" />
                  <span className="text-xs">Trusted</span>
                </div>
                <div className="flex items-center gap-2">
                  <div className="w-3 h-3 rounded-full bg-blue-500" />
                  <span className="text-xs">Member</span>
                </div>
                <div className="flex items-center gap-2">
                  <div className="w-3 h-3 rounded-full bg-gray-500" />
                  <span className="text-xs">Newcomer</span>
                </div>
                <div className="flex items-center gap-2">
                  <div className="w-3 h-3 rounded-full bg-red-500" />
                  <span className="text-xs">Banned</span>
                </div>
              </div>
            </CardContent>
          )}
        </Card>

        {/* Members List */}
        <Card>
          <CardHeader>
            <div className="flex flex-col md:flex-row gap-4 md:items-center md:justify-between">
              <CardTitle className="text-lg">All Members</CardTitle>
              <div className="flex gap-2">
                <div className="relative flex-1 md:w-64">
                  <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground" />
                  <Input
                    placeholder="Search..."
                    className="pl-9"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                  />
                </div>
                <Select value={filterLevel} onValueChange={setFilterLevel}>
                  <SelectTrigger className="w-32">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">All Levels</SelectItem>
                    <SelectItem value="newcomer">Newcomer</SelectItem>
                    <SelectItem value="member">Member</SelectItem>
                    <SelectItem value="trusted">Trusted</SelectItem>
                    <SelectItem value="vip">VIP</SelectItem>
                  </SelectContent>
                </Select>
                <Button variant="outline" size="icon" onClick={fetchData}>
                  <RefreshCw className="w-4 h-4" />
                </Button>
              </div>
            </div>
          </CardHeader>
          <CardContent>
            <div className="space-y-2">
              {filteredMembers.map((member) => (
                <motion.div
                  key={member.id}
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  className={`p-4 rounded-xl border ${
                    member.status === 'banned' ? 'bg-red-500/5 border-red-500/20' : 'bg-card border-border'
                  }`}
                >
                  <div className="flex items-center gap-4">
                    <div className={`w-10 h-10 rounded-full flex items-center justify-center ${
                      member.trust_level === 'vip' ? 'bg-amber-500/20' :
                      member.trust_level === 'trusted' ? 'bg-green-500/20' :
                      member.trust_level === 'member' ? 'bg-blue-500/20' : 'bg-gray-500/20'
                    }`}>
                      {member.trust_level === 'vip' ? <Star className="w-5 h-5 text-amber-500" /> :
                       member.trust_level === 'trusted' ? <Shield className="w-5 h-5 text-green-500" /> :
                       <Users className="w-5 h-5 text-muted-foreground" />}
                    </div>

                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2">
                        <p className="font-medium truncate">{member.full_name || member.first_name || member.username || 'Unknown'}</p>
                        {member.status === 'banned' && <Badge variant="destructive">Banned</Badge>}
                        {member.status === 'suspended' && <Badge variant="secondary">Suspended</Badge>}
                      </div>
                      <div className="flex items-center gap-3 text-xs text-muted-foreground mt-1">
                        {member.email && <span>{member.email}</span>}
                        {member.phone && <><span>•</span><span>{member.phone}</span></>}
                        {member.username && <><span>•</span><span>@{member.username}</span></>}
                        {member.inviter_name && (
                          <>
                            <span>•</span>
                            <span>Invited by: {member.inviter_name}</span>
                          </>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center gap-2">
                      <div className="text-right mr-4">
                        <p className="text-sm font-medium flex items-center gap-1">
                          <Star className="w-3 h-3" />
                          {member.reputation_score}
                        </p>
                        <p className="text-xs text-muted-foreground">
                          {member.invitees_count} invited
                        </p>
                      </div>

                      <Select
                        value={member.trust_level}
                        onValueChange={(val) => updateTrustLevel(member.id, val)}
                      >
                        <SelectTrigger className="w-28">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="newcomer">Newcomer</SelectItem>
                          <SelectItem value="member">Member</SelectItem>
                          <SelectItem value="trusted">Trusted</SelectItem>
                          <SelectItem value="vip">VIP</SelectItem>
                        </SelectContent>
                      </Select>

                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => openViolationDialog(member)}
                      >
                        <AlertTriangle className="w-4 h-4" />
                      </Button>
                    </div>
                  </div>
                </motion.div>
              ))}
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Violation Dialog */}
      <Dialog open={violationDialog} onOpenChange={setViolationDialog}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Record Violation</DialogTitle>
            <DialogDescription>
              Member: {selectedMember?.full_name}
              {selectedMember?.inviter_name && (
                <span className="block mt-1">
                  Guarantor: <strong>{selectedMember.inviter_name}</strong> (will be banned if action is "Ban")
                </span>
              )}
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-4">
            <div className="space-y-2">
              <label className="text-sm font-medium">Violation Type</label>
              <Select value={violationType} onValueChange={setViolationType}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="spam">Spam</SelectItem>
                  <SelectItem value="fraud">Fraud</SelectItem>
                  <SelectItem value="abuse">Abuse</SelectItem>
                  <SelectItem value="other">Other</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-2">
              <label className="text-sm font-medium">Description</label>
              <Textarea
                placeholder="Describe the violation..."
                value={violationDesc}
                onChange={(e) => setViolationDesc(e.target.value)}
              />
            </div>

            <div className="space-y-2">
              <label className="text-sm font-medium">Action</label>
              <Select value={violationAction} onValueChange={setViolationAction}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="warning">Warning (-20 rep)</SelectItem>
                  <SelectItem value="suspension">Suspension</SelectItem>
                  <SelectItem value="ban">Ban (+ ban guarantor)</SelectItem>
                </SelectContent>
              </Select>
            </div>

            {violationAction === "ban" && selectedMember?.inviter_name && (
              <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/20">
                <p className="text-sm text-red-600 dark:text-red-400">
                  ⚠️ This will also ban the guarantor: <strong>{selectedMember.inviter_name}</strong>
                </p>
              </div>
            )}

            <div className="flex gap-2 pt-2">
              <Button variant="outline" className="flex-1" onClick={() => setViolationDialog(false)}>
                Cancel
              </Button>
              <Button
                className="flex-1"
                variant="destructive"
                onClick={submitViolation}
                disabled={submittingViolation}
              >
                {submittingViolation ? "Saving..." : "Record Violation"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </AdminLayout>
  );
};

export default AdminClub;
