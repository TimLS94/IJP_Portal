"use client";

import { apiErrorDetail } from "@/lib/errors";
import { useState, useEffect } from "react";
import { useRouter, useParams } from "next/navigation";
import { useForm } from "react-hook-form";
import { FileText, ArrowLeft, Save, Eye, Newspaper, Lightbulb, Briefcase, FileCheck, Home, Trophy, Building2, Upload, Loader2 } from "lucide-react";
import Link from "next/link";
import { blogAPI } from "@/lib/api";
import toast from "react-hot-toast";

interface BlogForm {
  title: string;
  slug: string;
  content: string;
  excerpt: string;
  category: string;
  language: string;
  featured_image: string;
  meta_title: string;
  meta_description: string;
  status: string;
}

const languages = [
  { value: "de", label: "🇩🇪 Deutsch" },
  { value: "en", label: "🇬🇧 Englisch" },
  { value: "es", label: "🇪🇸 Spanisch" },
];

const categories = [
  { value: "news", label: "Neuigkeiten", icon: Newspaper },
  { value: "tips", label: "Tipps & Tricks", icon: Lightbulb },
  { value: "career", label: "Karriere-Ratgeber", icon: Briefcase },
  { value: "visa", label: "Visa & Arbeitserlaubnis", icon: FileCheck },
  { value: "living", label: "Leben in Deutschland", icon: Home },
  { value: "success_stories", label: "Erfolgsgeschichten", icon: Trophy },
  { value: "company", label: "Für Unternehmen", icon: Building2 },
];

export default function BlogEditorPage() {
  const router = useRouter();
  const params = useParams();
  const postId = params.id as string;
  const isNew = postId === "new";

  const [isLoading, setIsLoading] = useState(false);
  const [loadingPost, setLoadingPost] = useState(!isNew);
  const [uploading, setUploading] = useState(false);
  const { register, handleSubmit, reset, watch, setValue, formState: { errors } } = useForm<BlogForm>();

  const handleImageUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    try {
      const r = await blogAPI.uploadImage(file);
      setValue("featured_image", r.data.url, { shouldDirty: true });
      toast.success("Bild hochgeladen");
    } catch (err) {
      toast.error(apiErrorDetail(err, "Upload fehlgeschlagen"));
    } finally {
      setUploading(false);
      e.target.value = "";
    }
  };

  useEffect(() => {
    if (!isNew) {
      loadPost();
    }
  }, [postId, isNew]);

  const loadPost = async () => {
    try {
      const response = await blogAPI.adminGetPost(postId);
      const post = response.data;
      // Backend gibt is_published (bool), Form nutzt status (string)
      reset({ ...post, status: post.is_published ? "published" : "draft" });
    } catch (error) {
      toast.error("Fehler beim Laden des Artikels");
      router.push("/admin/blog");
    } finally {
      setLoadingPost(false);
    }
  };

  const onSubmit = async (data: BlogForm) => {
    setIsLoading(true);
    try {
      // Status bleibt unverändert — nur über den Toggle-Button änderbar
      const payload = { ...data, is_published: data.status === "published" };
      if (isNew) {
        await blogAPI.adminCreatePost(payload);
        toast.success("Artikel erstellt!");
      } else {
        await blogAPI.adminUpdatePost(postId, payload);
        toast.success("Artikel aktualisiert!");
      }
      router.push("/admin/blog");
    } catch (error) {
      toast.error(apiErrorDetail(error, "Fehler beim Speichern"));
    } finally {
      setIsLoading(false);
    }
  };

  const handlePublishToggle = async () => {
    if (isNew) return;
    try {
      await blogAPI.adminTogglePublish(postId);
      toast.success("Status geändert!");
      loadPost();
    } catch (error) {
      toast.error("Fehler beim Ändern des Status");
    }
  };

  if (loadingPost) {
    return (
      <div className="flex justify-center py-12">
        <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-primary-600"></div>
      </div>
    );
  }

  return (
    <div className="container mx-auto px-4 py-8">
      <Link href="/admin/blog" className="inline-flex items-center gap-2 text-primary-600 hover:text-primary-700 mb-6">
        <ArrowLeft className="h-4 w-4" />
        Zurück zur Übersicht
      </Link>

      <div className="flex items-center justify-between mb-8">
        <div className="flex items-center gap-3">
          <FileText className="h-8 w-8 text-primary-600" />
          <div>
            <h1 className="text-3xl font-bold text-gray-900">
              {isNew ? "Neuer Artikel" : "Artikel bearbeiten"}
            </h1>
            <p className="text-gray-600">
              {isNew ? "Erstellen Sie einen neuen Blog-Artikel" : "Bearbeiten Sie den Artikel"}
            </p>
          </div>
        </div>
        {!isNew && (
          <div className="flex gap-3">
            <Link
              href={
                watch("status") === "published"
                  ? watch("language") === "es"
                    ? `/blog/es/${watch("slug")}`
                    : watch("language") === "en"
                    ? `/blog/en/${watch("slug")}`
                    : `/blog/${watch("slug")}`
                  : `/admin/blog/${postId}/preview`
              }
              target="_blank"
              className="btn-secondary flex items-center gap-2"
            >
              <Eye className="h-4 w-4" />
              {watch("status") === "published" ? "Vorschau" : "Entwurf-Vorschau"}
            </Link>
            <button onClick={handlePublishToggle} className="btn-secondary">
              {watch("status") === "published" ? "Zurückziehen" : "Veröffentlichen"}
            </button>
          </div>
        )}
      </div>

      <form onSubmit={handleSubmit(onSubmit)} className="space-y-6">
        <div className="grid lg:grid-cols-3 gap-6">
          {/* Hauptinhalt */}
          <div className="lg:col-span-2 space-y-6">
            <div className="card">
              <div className="space-y-4">
                <div>
                  <label className="label">Titel *</label>
                  <input
                    type="text"
                    className={`input ${errors.title ? "border-red-500" : ""}`}
                    {...register("title", { required: "Titel ist erforderlich" })}
                  />
                  {errors.title && <p className="text-red-500 text-sm mt-1">{errors.title.message}</p>}
                </div>

                <div>
                  <label className="label">Slug *</label>
                  <input
                    type="text"
                    className="input"
                    placeholder="url-freundlicher-name"
                    {...register("slug", { required: true })}
                  />
                </div>

                <div>
                  <label className="label">Kurzfassung</label>
                  <textarea
                    className="input min-h-[100px]"
                    placeholder="Kurze Zusammenfassung für Vorschau..."
                    {...register("excerpt")}
                  />
                </div>

                <div>
                  <label className="label">Inhalt *</label>
                  <textarea
                    className="input min-h-[400px] font-mono text-sm"
                    placeholder="Artikel-Inhalt (Markdown unterstützt)..."
                    {...register("content", { required: true })}
                  />
                </div>
              </div>
            </div>
          </div>

          {/* Seitenleiste */}
          <div className="space-y-6">
            <div className="card">
              <h3 className="font-semibold mb-4">Einstellungen</h3>
              <div className="space-y-4">
                <div>
                  <label className="label">Sprache</label>
                  <select className="input" {...register("language")}>
                    {languages.map((lang) => (
                      <option key={lang.value} value={lang.value}>{lang.label}</option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="label">Kategorie</label>
                  <select className="input" {...register("category")}>
                    {categories.map((cat) => (
                      <option key={cat.value} value={cat.value}>{cat.label}</option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="label">Beitragsbild</label>
                  {watch("featured_image") ? (
                    <div className="mb-2">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img src={watch("featured_image")} alt="Vorschau" className="w-full max-h-40 object-cover rounded-lg border border-gray-200" />
                      <button
                        type="button"
                        onClick={() => setValue("featured_image", "", { shouldDirty: true })}
                        className="text-xs text-red-600 hover:underline mt-1"
                      >
                        Bild entfernen
                      </button>
                    </div>
                  ) : null}
                  <label className="inline-flex items-center gap-2 px-3 py-2 border border-gray-200 rounded-lg cursor-pointer hover:bg-gray-50 text-sm">
                    {uploading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}
                    {uploading ? "Wird hochgeladen…" : "Bild hochladen"}
                    <input type="file" accept="image/*" className="hidden" onChange={handleImageUpload} disabled={uploading} />
                  </label>
                  <input
                    type="text"
                    className="input mt-2"
                    placeholder="… oder Bild-URL einfügen"
                    {...register("featured_image")}
                  />
                </div>

                <div className="flex items-center gap-2 p-3 rounded-lg bg-gray-50 border border-gray-200">
                  <div className={`w-2 h-2 rounded-full ${watch("status") === "published" ? "bg-green-500" : "bg-yellow-400"}`} />
                  <span className="text-sm text-gray-700">
                    {watch("status") === "published" ? "Veröffentlicht" : "Entwurf"}
                  </span>
                  <span className="text-xs text-gray-400 ml-auto">via Button oben ändern</span>
                </div>
              </div>
            </div>

            <div className="card">
              <h3 className="font-semibold mb-4">SEO</h3>
              <div className="space-y-4">
                <div>
                  <label className="label">Meta-Titel</label>
                  <input
                    type="text"
                    className="input"
                    placeholder="SEO-Titel"
                    {...register("meta_title")}
                  />
                </div>

                <div>
                  <label className="label">Meta-Beschreibung</label>
                  <textarea
                    className="input min-h-[80px]"
                    placeholder="SEO-Beschreibung..."
                    {...register("meta_description")}
                  />
                </div>
              </div>
            </div>

            <button type="submit" disabled={isLoading} className="btn-primary w-full flex items-center justify-center gap-2">
              <Save className="h-4 w-4" />
              {isLoading ? "Wird gespeichert..." : "Speichern"}
            </button>
          </div>
        </div>
      </form>
    </div>
  );
}
