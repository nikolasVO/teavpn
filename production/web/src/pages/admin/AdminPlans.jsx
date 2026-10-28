import { useState, useEffect } from "react";
import axios from "axios";
import { Plus, Edit, Trash2, Star } from "lucide-react";
import { toast } from "sonner";

import { AdminLayout } from "./AdminDashboard";
import { Card, CardContent } from "../../components/ui/card";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";
import { Label } from "../../components/ui/label";
import { Badge } from "../../components/ui/badge";
import { Switch } from "../../components/ui/switch";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "../../components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../../components/ui/table";
import { API } from "../../App";

const AdminPlans = () => {
  const [plans, setPlans] = useState([]);
  const [loading, setLoading] = useState(true);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingPlan, setEditingPlan] = useState(null);
  const [formData, setFormData] = useState({
    name: "",
    duration_days: 30,
    price: 0,
    currency: "USD",
    devices_included: 1,
    extra_device_price: 0,
    features: [],
    popular: false
  });
  const [featuresText, setFeaturesText] = useState("");

  useEffect(() => {
    fetchPlans();
  }, []);

  const fetchPlans = async () => {
    try {
      const response = await axios.get(`${API}/admin/plans`);
      setPlans(response.data);
    } catch (error) {
      toast.error("Failed to load plans");
    } finally {
      setLoading(false);
    }
  };

  const openCreateDialog = () => {
    setEditingPlan(null);
    setFormData({
      name: "",
      duration_days: 30,
      price: 0,
      currency: "USD",
      devices_included: 1,
      extra_device_price: 0,
      features: [],
      popular: false
    });
    setFeaturesText("");
    setDialogOpen(true);
  };

  const openEditDialog = (plan) => {
    setEditingPlan(plan);
    setFormData({
      name: plan.name,
      duration_days: plan.duration_days,
      price: plan.price,
      currency: plan.currency,
      devices_included: plan.devices_included,
      extra_device_price: plan.extra_device_price,
      features: plan.features || [],
      popular: plan.popular
    });
    setFeaturesText((plan.features || []).join("\n"));
    setDialogOpen(true);
  };

  const handleSubmit = async () => {
    const features = featuresText.split("\n").filter(f => f.trim());
    const data = { ...formData, features };

    try {
      if (editingPlan) {
        await axios.put(`${API}/admin/plans/${editingPlan.id}`, data);
        toast.success("Plan updated");
      } else {
        await axios.post(`${API}/admin/plans`, data);
        toast.success("Plan created");
      }
      setDialogOpen(false);
      fetchPlans();
    } catch (error) {
      toast.error(error.response?.data?.detail || "Operation failed");
    }
  };

  const handleDelete = async (planId) => {
    if (!confirm("Are you sure you want to delete this plan?")) return;

    try {
      await axios.delete(`${API}/admin/plans/${planId}`);
      toast.success("Plan deleted");
      fetchPlans();
    } catch (error) {
      toast.error(error.response?.data?.detail || "Delete failed");
    }
  };

  const toggleActive = async (plan) => {
    try {
      await axios.put(`${API}/admin/plans/${plan.id}`, { active: !plan.active });
      fetchPlans();
    } catch (error) {
      toast.error("Failed to update plan");
    }
  };

  return (
    <AdminLayout title="Plans">
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <p className="text-muted-foreground">Manage subscription plans</p>
          <Button onClick={openCreateDialog} data-testid="add-plan-btn">
            <Plus className="w-5 h-5 mr-2" />
            Add Plan
          </Button>
        </div>

        <Card>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Name</TableHead>
                  <TableHead>Duration</TableHead>
                  <TableHead>Price</TableHead>
                  <TableHead>Devices</TableHead>
                  <TableHead>Popular</TableHead>
                  <TableHead>Active</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {plans.map((plan) => (
                  <TableRow key={plan.id}>
                    <TableCell className="font-medium">{plan.name}</TableCell>
                    <TableCell>{plan.duration_days} days</TableCell>
                    <TableCell>${plan.price} {plan.currency}</TableCell>
                    <TableCell>{plan.devices_included}</TableCell>
                    <TableCell>
                      {plan.popular && <Star className="w-4 h-4 text-amber-500 fill-amber-500" />}
                    </TableCell>
                    <TableCell>
                      <Switch checked={plan.active} onCheckedChange={() => toggleActive(plan)} />
                    </TableCell>
                    <TableCell className="text-right">
                      <div className="flex justify-end gap-2">
                        <Button size="sm" variant="ghost" onClick={() => openEditDialog(plan)}>
                          <Edit className="w-4 h-4" />
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => handleDelete(plan.id)}>
                          <Trash2 className="w-4 h-4 text-destructive" />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
                {plans.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={7} className="text-center py-8 text-muted-foreground">
                      No plans found
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </div>

      {/* Plan Dialog */}
      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>{editingPlan ? "Edit Plan" : "Add Plan"}</DialogTitle>
          </DialogHeader>
          <div className="space-y-4 py-4">
            <div className="space-y-2">
              <Label>Name</Label>
              <Input
                value={formData.name}
                onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                placeholder="1 Month"
                data-testid="plan-name"
              />
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div className="space-y-2">
                <Label>Duration (days)</Label>
                <Input
                  type="number"
                  value={formData.duration_days}
                  onChange={(e) => setFormData({ ...formData, duration_days: parseInt(e.target.value) })}
                  data-testid="plan-duration"
                />
              </div>
              <div className="space-y-2">
                <Label>Price ($)</Label>
                <Input
                  type="number"
                  step="0.01"
                  value={formData.price}
                  onChange={(e) => setFormData({ ...formData, price: parseFloat(e.target.value) })}
                  data-testid="plan-price"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div className="space-y-2">
                <Label>Devices Included</Label>
                <Input
                  type="number"
                  value={formData.devices_included}
                  onChange={(e) => setFormData({ ...formData, devices_included: parseInt(e.target.value) })}
                  data-testid="plan-devices"
                />
              </div>
              <div className="space-y-2">
                <Label>Extra Device Price</Label>
                <Input
                  type="number"
                  step="0.01"
                  value={formData.extra_device_price}
                  onChange={(e) => setFormData({ ...formData, extra_device_price: parseFloat(e.target.value) })}
                  data-testid="plan-extra-price"
                />
              </div>
            </div>
            <div className="space-y-2">
              <Label>Features (one per line)</Label>
              <textarea
                className="w-full h-24 px-3 py-2 rounded-md border border-input bg-background text-sm"
                value={featuresText}
                onChange={(e) => setFeaturesText(e.target.value)}
                placeholder="Unlimited bandwidth&#10;All servers&#10;24/7 support"
                data-testid="plan-features"
              />
            </div>
            <div className="flex items-center gap-2">
              <Switch
                checked={formData.popular}
                onCheckedChange={(checked) => setFormData({ ...formData, popular: checked })}
              />
              <Label>Mark as Popular</Label>
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDialogOpen(false)}>Cancel</Button>
            <Button onClick={handleSubmit} data-testid="save-plan-btn">
              {editingPlan ? "Update" : "Create"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </AdminLayout>
  );
};

export default AdminPlans;
