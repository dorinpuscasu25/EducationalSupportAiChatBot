// Command knowledge validates, imports and exports knowledge-only releases.
// It never starts folder synchronisation and never replaces application data.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"path/filepath"

	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/database"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/internal/knowledge"
	"github.com/dorinpuscasu25/EducationalSupportAiChatBot/apps/api/pkg/logger"
	"github.com/joho/godotenv"
	"gorm.io/driver/postgres"
	"gorm.io/gorm"
)

func main() {
	if err := run(os.Args[1:]); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run(args []string) error {
	if len(args) == 0 || (args[0] != "import" && args[0] != "export" && args[0] != "validate") {
		return errors.New("usage: knowledge {validate|import|export} --file release.json [--allow-unembedded] [--overwrite]")
	}
	command := args[0]
	flags := flag.NewFlagSet(command, flag.ContinueOnError)
	file := flags.String("file", "", "Knowledge release JSON file")
	allowUnembedded := flags.Bool("allow-unembedded", false, "Allow text-only chunks; intended for local preparation/demo")
	overwrite := flags.Bool("overwrite", false, "Allow replacing an existing export file")
	if err := flags.Parse(args[1:]); err != nil {
		return err
	}
	if *file == "" || flags.NArg() != 0 {
		return errors.New("supply --file and no positional arguments")
	}
	_ = godotenv.Load()
	embedder := knowledge.NewEmbedderFromEnv()
	options := knowledge.ReleaseOptions{Model: embedder.Model(), Dimension: embedder.Dim(), AllowUnembedded: *allowUnembedded}
	var release *knowledge.Release
	if command != "export" {
		reader, err := os.Open(*file)
		if err != nil {
			return err
		}
		release, err = knowledge.ReadRelease(reader, options)
		reader.Close()
		if err != nil {
			return err
		}
		if command == "validate" {
			fmt.Printf("Valid knowledge release: %d documents; model %s; dimension %d\n", len(release.Documents), release.EmbeddingModel, release.Dimension)
			return nil
		}
	}
	logger.Init("development")
	defer logger.Sync()

	// Read the existing dimension before normal setup: SetupDB may recreate an
	// incompatible vector column, which snapshot commands must never do.
	if err := preflightDimension(context.Background(), embedder.Dim()); err != nil {
		return err
	}
	db, err := database.SetupDB(embedder.Dim())
	if err != nil {
		return err
	}
	connection, err := db.DB()
	if err != nil {
		return err
	}
	defer connection.Close()
	if command == "import" {
		report, err := knowledge.ImportRelease(context.Background(), db, release, options)
		if err != nil {
			return err
		}
		encoded, _ := json.MarshalIndent(report, "", "  ")
		fmt.Println(string(encoded))
		return nil
	}
	release, err = knowledge.ExportRelease(context.Background(), db, embedder.Model(), embedder.Dim())
	if err != nil {
		return err
	}
	if err := writeRelease(*file, release, *overwrite); err != nil {
		return err
	}
	fmt.Printf("Exported %d knowledge documents to %s\n", len(release.Documents), *file)
	return nil
}

func preflightDimension(ctx context.Context, dimension int) error {
	dsn := fmt.Sprintf("host=%s port=%s user=%s password=%s dbname=%s sslmode=%s TimeZone=%s",
		os.Getenv("DB_HOST"), os.Getenv("DB_PORT"), os.Getenv("DB_USER"), os.Getenv("DB_PASSWORD"),
		os.Getenv("DB_NAME"), os.Getenv("DB_SSLMODE"), os.Getenv("DB_TIMEZONE"))
	db, err := gorm.Open(postgres.Open(dsn), &gorm.Config{Logger: logger.NewGormLogger()})
	if err != nil {
		return fmt.Errorf("knowledge database preflight: %w", err)
	}
	connection, err := db.DB()
	if err != nil {
		return err
	}
	defer connection.Close()
	return knowledge.CheckReleaseDatabaseDimension(ctx, db, dimension)
}

func writeRelease(filename string, release *knowledge.Release, overwrite bool) error {
	if info, err := os.Lstat(filename); err == nil {
		if !info.Mode().IsRegular() {
			return errors.New("export target must be a regular file, not a symlink or directory")
		}
		if !overwrite {
			return errors.New("export target already exists; use --overwrite to replace it")
		}
	} else if !errors.Is(err, os.ErrNotExist) {
		return err
	}
	folder := filepath.Dir(filename)
	if err := os.MkdirAll(folder, 0700); err != nil {
		return err
	}
	temporary, err := os.CreateTemp(folder, ".knowledge-release-*.json")
	if err != nil {
		return err
	}
	defer os.Remove(temporary.Name())
	encoder := json.NewEncoder(temporary)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(release); err != nil {
		temporary.Close()
		return err
	}
	if err := temporary.Sync(); err != nil {
		temporary.Close()
		return err
	}
	if err := temporary.Close(); err != nil {
		return err
	}
	return os.Rename(temporary.Name(), filename)
}
