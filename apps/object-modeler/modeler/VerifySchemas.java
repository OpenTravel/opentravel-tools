import java.nio.file.Files;
import java.nio.file.Path;
import javax.xml.XMLConstants;
import javax.xml.transform.stream.StreamSource;
import javax.xml.validation.SchemaFactory;

class VerifySchemas {
    public static void main(String[] args) throws Exception {
        Path root = Path.of(args[0]);
        SchemaFactory factory = SchemaFactory.newDefaultInstance();
        factory.setProperty(XMLConstants.ACCESS_EXTERNAL_DTD, "");
        factory.setProperty(XMLConstants.ACCESS_EXTERNAL_SCHEMA, "file");
        try (var files = Files.walk(root)) {
            for (Path file : files.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".xsd"))
                                  .sorted().toList()) {
                try {
                    factory.newSchema(file.toFile());
                    report(root.relativize(file), null);
                } catch (Exception error) {
                    report(root.relativize(file), error);
                }
            }
        }
        for (int i = 1; i < args.length; i += 2) {
            Path file = root.resolve(args[i]);
            Path schema = root.resolve(args[i + 1]);
            try {
                var validator = factory.newSchema(schema.toFile()).newValidator();
                validator.setProperty(XMLConstants.ACCESS_EXTERNAL_DTD, "");
                validator.setProperty(XMLConstants.ACCESS_EXTERNAL_SCHEMA, "file");
                validator.validate(new StreamSource(file.toFile()));
                report(root.relativize(file), null);
            } catch (Exception error) {
                report(root.relativize(file), error);
            }
        }
    }

    private static void report(Path file, Exception error) {
        String message = error == null ? "" : error.toString().replaceAll("[\\r\\n\\t]+", " ");
        System.out.printf("%s\t%s\t%s%n", error == null ? "PASS" : "FAIL", file, message);
    }
}
